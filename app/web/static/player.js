/* Laterna player: direct play or transcoded fMP4 with server-side seeking. */
(() => {
  const $ = s => document.querySelector(s);
  const video = $("#video"), seek = $("#seek"), player = $("#player");
  const itemId = LATERNA.pageId;
  const params = new URLSearchParams(location.search);
  let info, item, duration = 0, offset = 0, mode = "direct", nextEp = null, prevEp = null;
  const sessionId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/[^a-z0-9]/gi, "");
  const P = LATERNA.prefs || {};
  let quality = localStorage.getItem("laterna.quality") || "auto", audio = null, subtitle = null, burn = false, useOptimized = false;
  let queue = [], quality_used = "auto";   // pre-roll: Vorspann
  let seeking = false, progressTimer, idleTimer, lastReported = 0, ended = false, inTrailer = false, mainStart = 0;

  // embedded as an overlay of the page that was clicked (app.js): that click counts for the browser's autoplay rule,
  // so the movie starts at once. Leaving closes the overlay instead of navigating inside the frame.
  const embedded = (() => { try { return window.parent !== window && window.parent.location.origin === location.origin; } catch (e) { return false; } })();
  // where "Zurück" leads (Einstellungen › Allgemein › "Zurück nach einer Folge", user request 2026-11-17): an episode goes to its
  // series page by default, "origin" goes back to the page the playback was started from (e.g. the home page)
  const backHref = () => $("#back").href;
  const toOrigin = () => item && item.type === "episode" && P.player_back === "origin";
  const leaveBack = () => {
    if (!toOrigin()) return leave(backHref());
    if (embedded) return leave(null);                    // the overlay closes over the page it was opened from
    if (history.length > 1 && document.referrer.startsWith(location.origin)) { history.back(); return; }
    location.href = backHref();
  };
  const leave = href => {
    if (!embedded) { location.href = href; return; }
    saveNow();   // the overlay is removed without beforeunload: save the position first
    window.parent.postMessage({laterna: "close", href}, location.origin);
  };
  // last position on leaving: beforeunload (own page) and pagehide (also fires when the overlay frame is removed)
  let savedOnExit = false;
  function saveNow() {
    if (savedOnExit || ended || inTrailer || !info || !navigator.sendBeacon) return;
    savedOnExit = true;
    navigator.sendBeacon(`/api/items/${itemId}/progress`, new Blob([JSON.stringify({position: cur(), duration, session_id: sessionId})], {type: "application/json"}));
  }
  if (embedded) window.parent.postMessage({laterna: "url", href: location.pathname + location.search}, location.origin);
  const fmt = s => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); };
  const cur = () => offset + (video.currentTime || 0);
  // rechts neben dem Zeitbalken: Restzeit (läuft herunter) oder Gesamtlänge - Klick schaltet um, wird gemerkt
  let showRemain = localStorage.getItem("laterna_timeright") !== "total";
  const updDur = t => { const el = $("#tdur"); if (el) el.textContent = showRemain && duration ? "-" + fmt(duration - t) : fmt(duration); };
  const api = async (p, o = {}) => { const r = await fetch("/api" + p, {headers: {"Content-Type": "application/json"}, ...o, body: o.body ? JSON.stringify(o.body) : undefined}); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText); return r.json(); };

  // quality rules from the settings: Heimnetz (pref "quality") vs. Internet ("quality_remote" in kbit/s)
  const REMOTE_PROFILE = {"8000": "1080p", "4000": "720p", "1500": "480p", "800": "360p"};
  function effectiveQuality() {
    if (quality !== "auto") return quality;
    if (info.client_local) return P.quality && P.quality !== "auto" ? P.quality : "auto";
    const lim = P.quality_remote || "original";
    if (lim === "original") return "auto";
    if (P.direct_small !== false && info.bitrate && info.bitrate / 1000 <= +lim) return "auto";  // small enough: keep original
    return REMOTE_PROFILE[lim] || "720p";
  }
  function streamUrl(start) {
    const q = new URLSearchParams();
    const eq = effectiveQuality();
    const directOk = P.direct_play !== false && (audio === null || audio === defaultAudio()) && !burn;
    useOptimized = eq === "auto" && directOk && !info.can_direct_play && !!info.optimized;
    if (useOptimized) { mode = "direct"; return `${info.optimized.url}&session=${sessionId}`; }
    const useDirect = (eq === "auto" || eq === "original") ? info.can_direct_play && directOk : false;
    mode = useDirect ? "direct" : "transcode";
    if (!useDirect) { if (P.direct_stream === false) q.set("copy", "false"); if (P.normalize_downmix !== false) q.set("normalize", "true"); }
    quality_used = eq;
    q.set("method", useDirect ? "direct" : "transcode");
    q.set("quality", eq === "auto" ? (useDirect ? "original" : "1080p") : eq);
    if (!useDirect) { q.set("start", start.toFixed(2)); }
    if (audio !== null) q.set("audio", audio);
    if (burn && subtitle !== null) { q.set("subtitle", subtitle); q.set("burn", "true"); }
    if (sessionId) q.set("session", sessionId);
    return `/api/items/${itemId}/stream?${q}`;
  }
  const defaultAudio = () => { const a = info.audio.find(s => s.default) || info.audio[0]; return a ? a.index : null; };

  // still frame of the target position while a jump loads (instead of a grey or black picture)
  const pframe = document.getElementById("pframe");
  function showFrame(t) {
    if (!pframe || inTrailer) return;
    pframe.onload = () => { if (player.classList.contains("buffering") || video.seeking) pframe.hidden = false; };
    pframe.src = `/api/items/${itemId}/frame?t=${Math.round(t)}`;
  }
  const hideFrame = () => { if (pframe) pframe.hidden = true; };
  video.addEventListener("playing", hideFrame);
  video.addEventListener("seeked", () => { if (!video.paused) hideFrame(); });

  function load(start) {
    ended = false;
    if (start > 1) showFrame(start);
    player.classList.add("buffering");
    $("#perror").hidden = true;
    const url = streamUrl(start);
    offset = mode === "transcode" ? start : 0;
    video.src = url;
    video.load();
    if (mode === "direct" && start > 0) video.currentTime = start;
    tryPlay();
    $("#pmethod").textContent = useOptimized ? `Optimierte Version (${info.optimized.profile})` : mode === "direct" ? "Direct Play" : `Transcode ${quality_used === "auto" ? "1080p" : quality_used} (${info.hw})${info.client_local ? "" : " · Internet"}`;
    applySubtitle(start);
  }

  function applySubtitle(start) {
    [...video.querySelectorAll("track")].forEach(t => t.remove());
    if (subtitle === null || burn) return;
    const t = document.createElement("track");
    t.kind = "subtitles"; t.label = "Untertitel"; t.default = true;
    t.src = typeof subtitle === "string" ? `/api/items/${itemId}/subtitles/external/${encodeURIComponent(subtitle)}` : `/api/items/${itemId}/subtitles/${subtitle}.vtt?start=${mode === "transcode" ? start.toFixed(2) : 0}`;
    video.appendChild(t);
    setTimeout(() => { for (const tt of video.textTracks) tt.mode = "showing"; }, 100);
  }

  function doSeek(t) {
    if (inTrailer) { video.currentTime = Math.max(0, t - offset); return; }
    t = Math.max(0, Math.min(duration || t, t));
    if (mode === "direct") { showFrame(t); video.currentTime = t; }
    else { load(t); }
  }

  async function report(force) {
    const pos = cur();
    if (!force && Math.abs(pos - lastReported) < 5) return;
    lastReported = pos;
    try { await api(`/items/${itemId}/progress`, {method: "POST", body: {position: pos, duration, session_id: sessionId}}); } catch {}
  }

  function fillSelect(sel, options, value) {
    sel.innerHTML = options.map(o => `<option value="${o.value}">${o.label}</option>`).join("");
    sel.value = value;
    sel.hidden = options.length <= 1;
  }

  async function init() {
    [info, item] = await Promise.all([api(`/items/${itemId}/playback-info`), api(`/items/${itemId}`)]);
    duration = info.duration || 0;
    updDur(cur());
    $("#ptitle").textContent = item.type === "episode" ? `${item.show ? item.show.title + " · " : ""}S${item.season_number} E${epNum(item)} · ${item.title}` : item.title;
    $("#back").href = item.type === "episode" && item.parent ? `/item/${item.parent.id}` : `/item/${itemId}`;
    if (embedded) window.parent.postMessage({laterna: "back", href: toOrigin() ? null : new URL($("#back").href).pathname}, location.origin);  // for the browser/phone back key
    document.title = item.title + " – Laterna";
    const srcH = (info.video || {}).height || 0, profH = {"1080p": 1080, "720p": 720, "480p": 480, "360p": 360};
    let qs = info.qualities.filter(q => q !== "original" && (!srcH || (profH[q] || 0) <= srcH));
    if (!qs.length) qs = info.qualities.filter(q => q !== "original").slice(-1);
    const qopts = [{value: "auto", label: "Auto"}, ...qs.map(q => ({value: q, label: q}))];
    if (info.can_direct_play) qopts.push({value: "original", label: "Original (Direct)"});
    if (!qopts.some(o => o.value === quality)) quality = "auto";
    fillSelect($("#selquality"), qopts, quality);
    const audioLabel = (a, i) => { const n = langName(a.language) || a.title || ("Tonspur " + (i + 1)); const ch = a.channels > 2 ? ` ${a.channels - 1}.1` : a.channels === 1 ? " Mono" : ""; return `${n}${langTagNote(a, langName)} · ${codecName(a.codec)}${ch}`; };
    fillSelect($("#selaudio"), info.audio.map((a, i) => ({value: a.index, label: audioLabel(a, i)})), defaultAudio());
    audio = info.audio.length ? +$("#selaudio").value : null;
    const subs = [{value: "", label: "Keine Untertitel"},
      ...info.subtitles.map((s, i) => ({value: s.index, label: `${langName(s.language) || s.title || ("Untertitel " + (i + 1))}${s.forced ? " (nur fremdsprachige Stellen)" : ""}${s.burn_only ? " · eingebrannt" : ""}`})),
      ...info.external_subtitles.map(s => ({value: "ext:" + s.name, label: `${s.language} (extern)`}))];
    fillSelect($("#selsub"), subs, ""); $("#selsub").hidden = subs.length <= 1;
    autoSelectTracks();
    applySubStyle();
    let start = params.has("t") ? +params.get("t") : (item.progress && !item.progress.watched && item.progress.position > 30 ? item.progress.position : 0);
    if (item.type === "episode") {
      nextEp = await api(`/items/${itemId}/next`).catch(() => null); if (nextEp) $("#btnnext").hidden = false;
      prevEp = await api(`/items/${itemId}/previous`).catch(() => null); if (prevEp) $("#btnprev").hidden = false;
    }
    progressTimer = setInterval(() => !video.paused && !inTrailer && report(false), 10000);
    queue = (info.preroll || []).slice();
    if (queue.length && start === 0 && !params.has("t")) return playTrailer(start);
    load(start);
  }

  // ISO 639-2 variants (ger/deu, fre/fra, ...)
  const LANG_ALIASES = {ger: ["ger", "deu", "de"], eng: ["eng", "en"], fre: ["fre", "fra", "fr"], ita: ["ita", "it"], spa: ["spa", "es"], tur: ["tur", "tr"], pol: ["pol", "pl"],
    rus: ["rus", "ru"], jpn: ["jpn", "ja"], kor: ["kor", "ko"], nld: ["nld", "dut", "nl"], por: ["por", "pt"]};
  const langIs = (l, want) => !!want && (LANG_ALIASES[want] || [want]).includes((l || "").toLowerCase());
  const LANG_NAMES = {ger: "Deutsch", deu: "Deutsch", de: "Deutsch", eng: "Englisch", en: "Englisch", fre: "Französisch", fra: "Französisch", ita: "Italienisch", spa: "Spanisch", tur: "Türkisch",
    pol: "Polnisch", rus: "Russisch", jpn: "Japanisch", kor: "Koreanisch", nld: "Niederländisch", dut: "Niederländisch", por: "Portugiesisch", cze: "Tschechisch", ces: "Tschechisch", hun: "Ungarisch",
    swe: "Schwedisch", dan: "Dänisch", nor: "Norwegisch", fin: "Finnisch", gre: "Griechisch", ell: "Griechisch", chi: "Chinesisch", zho: "Chinesisch", ara: "Arabisch", hin: "Hindi", ukr: "Ukrainisch", und: ""};
  const langName = c => LANG_NAMES[(c || "").toLowerCase()] || (c ? c.toUpperCase() : "");
  const codecName = c => ({aac: "AAC", ac3: "Dolby Digital", eac3: "Dolby Digital+", dts: "DTS", truehd: "TrueHD", flac: "FLAC", mp3: "MP3", opus: "Opus", vorbis: "Vorbis", subrip: "SRT", ass: "ASS", webvtt: "VTT", hdmv_pgs_subtitle: "PGS", dvd_subtitle: "DVD"})[c] || (c || "").toUpperCase();
  function autoSelectTracks() {
    const sl = info.server_lang || {};
    const useServer = sl.auto_select !== false;
    const audioLang = P.audio_lang || (useServer ? sl.audio : "");
    const smode = P.sub_mode === "smart" ? "auto" : P.sub_mode && P.sub_mode !== "auto" ? P.sub_mode : (useServer ? sl.sub_mode || "auto" : "auto");
    const subLang = P.sub_lang || (useServer ? sl.sub_lang : "") || audioLang;
    if (audioLang) { const a = info.audio.find(x => langIs(x.language, audioLang)); if (a) { audio = a.index; $("#selaudio").value = a.index; } }
    const chosenAudio = info.audio.find(x => x.index === audio) || info.audio[0];
    const subsIn = l => info.subtitles.filter(x => !l || langIs(x.language, l));
    let pick = null;
    if (smode === "always") pick = subsIn(subLang)[0] || (subLang ? null : info.subtitles[0]);
    else if (smode === "forced") pick = subsIn(subLang).find(x => x.forced) || info.subtitles.find(x => x.forced);
    else if (smode === "auto") {
      pick = subsIn(subLang).find(x => x.forced);
      if (!pick && subLang && chosenAudio && chosenAudio.language && !langIs(chosenAudio.language, subLang)) pick = subsIn(subLang)[0];  // foreign audio -> subtitles
    }
    if (pick) {
      subtitle = pick.index; $("#selsub").value = pick.index;
      burn = P.sub_burn === "always" || !!pick.burn_only;
    }
  }
  function applySubStyle() {
    const color = {white: "#fff", yellow: "#ffe14d", cyan: "#7fe7ff", green: "#7dff8a"}[P.sub_color] || "#fff";
    const size = {small: "0.85em", normal: "1.1em", large: "1.45em", huge: "1.9em"}[P.sub_size] || "1.1em";
    const st = document.createElement("style");
    st.textContent = `video::cue{color:${color};font-size:${size};background:#000b}`;
    document.head.appendChild(st);
    if (P.sub_position === "top") {
      video.textTracks.addEventListener("addtrack", e => { const t = e.track; t.addEventListener("cuechange", () => { for (const c of t.activeCues || []) { c.line = 1; c.snapToLines = true; } }); });
    }
  }

  // pre-roll before the movie: Vorspann videos (settings: Extras)
  function playTrailer(start) {
    inTrailer = true; mainStart = start;
    if (!$("#skiptrailer")) {
      const skip = document.createElement("button");
      skip.id = "skiptrailer"; skip.className = "skiptrailer"; skip.textContent = "Überspringen ›";
      skip.onclick = () => endTrailer(false); player.appendChild(skip);
    }
    const t = queue.shift();
    $("#pmethod").textContent = t.title === "Vorspann" ? "Vorspann" : `Trailer: ${t.title}`;
    video.src = t.url; video.load(); tryPlay();
  }
  // autoplay refused by the browser (page opened without a click: reload, auto-advance, new tab, strict autoplay policy):
  // instead of buffering forever behind a spinner, show one big play button - a click is all the browser wants
  function tryPlay() {
    const p = video.play();
    if (!p || !p.catch) return;
    p.then(() => { const b = $("#bigplay"); if (b) b.remove(); }).catch(e => {
      if (!e || e.name !== "NotAllowedError" || $("#bigplay")) return;
      player.classList.remove("buffering");
      const b = document.createElement("button");
      b.id = "bigplay"; b.className = "bigplay"; b.title = "Abspielen"; b.innerHTML = "&#9654;";
      b.onclick = () => { b.remove(); player.classList.add("buffering"); video.play().catch(() => {}); };
      player.appendChild(b);
    });
  }
  function endTrailer(next) {
    if (!inTrailer) return;
    if (next === true && queue.length) return playTrailer(mainStart);
    inTrailer = false; queue = [];
    const b = $("#skiptrailer"); if (b) b.remove();
    load(mainStart);
  }

  // events
  video.addEventListener("loadedmetadata", () => { if (mode === "direct" && video.duration && isFinite(video.duration)) { duration = video.duration; updDur(cur()); } });
  video.addEventListener("timeupdate", () => { if (inTrailer) { $("#tcur").textContent = fmt(video.currentTime); seek.value = video.duration ? video.currentTime / video.duration * 1000 : 0; return; } if (!seeking) { seek.value = duration ? cur() / duration * 1000 : 0; $("#tcur").textContent = fmt(cur()); updDur(cur()); } });
  video.addEventListener("waiting", () => player.classList.add("buffering"));
  video.addEventListener("playing", () => { player.classList.remove("buffering"); $("#btnplay").textContent = "⏸"; });
  video.addEventListener("pause", () => { $("#btnplay").textContent = "▶"; if (!inTrailer) report(true); });
  video.addEventListener("ended", async () => {
    if (inTrailer) return endTrailer(true);
    if (ended) return; ended = true;
    // transcode stream may end early if ffmpeg stops; treat as ended only near the end
    if (duration && cur() < duration - 15 && mode === "transcode") { load(cur()); return; }
    await api(`/items/${itemId}/progress`, {method: "POST", body: {position: duration, duration, watched: true, session_id: sessionId}}).catch(() => {}); try { localStorage.setItem("laterna.watchedChanged", String(Date.now())); } catch (e) {}
    if (nextEp) goNext(); else leaveBack();  // series: the next episode starts by itself (like Disney+/Netflix)
  });
  // transcoded stream dropped (MEDIA_ERR_NETWORK, e.g. after a long pause): reconnect at the current position by itself,
  // the error only shows when that keeps failing (3 attempts within 2 minutes)
  let netRetries = [];
  video.addEventListener("error", () => {
    player.classList.remove("buffering");
    if (inTrailer) return endTrailer(true);
    if (mode === "transcode" && video.error && video.error.code === 2) {
      const now = Date.now(); netRetries = netRetries.filter(x => now - x < 120000);
      if (netRetries.length < 3) { netRetries.push(now); const t = cur(); setTimeout(() => load(t), 800 * netRetries.length); return; }
    }
    if (mode === "direct" && quality === "auto") { quality = "1080p"; $("#selquality").value = "auto"; info.can_direct_play = false; load(cur()); return; }
    $("#perror").textContent = "Wiedergabe fehlgeschlagen" + (video.error ? ` (Code ${video.error.code})` : ""); $("#perror").hidden = false;
    const src = video.currentSrc || video.src;
    if (src && !inTrailer) fetch(src).then(async r => {
      if (!r.ok) { const j = await r.json().catch(() => ({})); $("#perror").textContent = "Wiedergabe fehlgeschlagen: " + (j.detail || `HTTP ${r.status}`); }
      try { r.body && r.body.cancel(); } catch {}
    }).catch(() => {});
  });
  seek.addEventListener("input", () => { seeking = true; $("#tcur").textContent = fmt(seek.value / 1000 * duration); updDur(seek.value / 1000 * duration); });
  $("#tdur").addEventListener("click", e => { e.stopPropagation(); showRemain = !showRemain; localStorage.setItem("laterna_timeright", showRemain ? "remain" : "total"); updDur(seeking ? seek.value / 1000 * duration : cur()); });
  seek.addEventListener("change", () => { seeking = false; if (inTrailer) { video.currentTime = seek.value / 1000 * (video.duration || 0); return; } doSeek(seek.value / 1000 * duration); });
  $("#btnplay").onclick = () => video.paused ? video.play() : video.pause();
  video.onclick = $("#btnplay").onclick;  // mouse: click = pause; touch devices: see below (tap = controls, double tap = pause)
  $("#btnback").onclick = () => doSeek(cur() - 10);
  $("#btnfwd").onclick = () => doSeek(cur() + 10);
  $("#back").addEventListener("click", e => { if (embedded || toOrigin()) { e.preventDefault(); leaveBack(); } });
  $("#btnfs").onclick = () => document.fullscreenElement ? document.exitFullscreen() : player.requestFullscreen();
  $("#btnnext").onclick = () => { report(true); location.href = `/play/${nextEp.id}`; };
  $("#btnprev").onclick = () => { report(false); location.href = `/play/${prevEp.id}?t=0`; };  // previous episode: always from the beginning
  $("#selquality").onchange = e => { quality = e.target.value; localStorage.setItem("laterna.quality", quality); load(cur()); };
  $("#selaudio").onchange = e => { audio = +e.target.value; load(cur()); };
  $("#selsub").onchange = e => {
    const v = e.target.value;
    if (v === "") { subtitle = null; burn = false; applySubtitle(cur()); return; }
    if (v.startsWith("ext:")) { subtitle = v.slice(4); burn = false; applySubtitle(cur()); return; }
    subtitle = +v; const s = info.subtitles.find(x => x.index === subtitle);
    burn = !!(s && s.burn_only);
    if (burn) load(cur()); else applySubtitle(cur());
  };
  document.addEventListener("keydown", e => {
    if (e.target.tagName === "SELECT" || e.target.tagName === "INPUT") return;
    if (e.code === "Space" || e.key === "k") { e.preventDefault(); $("#btnplay").onclick(); }
    else if (e.key === "ArrowLeft") doSeek(cur() - 10);
    else if (e.key === "ArrowRight") doSeek(cur() + 10);
    else if (e.key === "f") $("#btnfs").onclick();
    else if (e.key === "m") video.muted = !video.muted;
    else if (e.key === "Escape") leaveBack();
  });
  // "Intro überspringen" / "Abspann überspringen": segments detected by the server (settings › Serien)
  const skipBtn = document.createElement("button"); skipBtn.className = "skipbtn"; skipBtn.hidden = true; player.appendChild(skipBtn);
  // "Als Nächstes in N" like Disney+ and Netflix: in the credits (or the last seconds) a card counts down, then the next
  // episode starts on its own. Click/Enter starts it at once, "Schließen" lets the credits run - the next one follows at the end.
  // without any credits mark the card appears NEXT_EARLY s before the end; only detected credits jump after the short
  // countdown - an estimate (from the other episodes) or no mark counts down to the end of the file, nothing is cut off
  const NEXT_COUNT = 10, NEXT_EARLY = 30, RING = 2 * Math.PI * 38;
  const nextCard = document.createElement("div"); nextCard.className = "nextcard"; nextCard.hidden = true; player.appendChild(nextCard);
  let skipAction = null, cardFor = null, cardFrom = null, cardLen = NEXT_COUNT, cardClosed = false, goingNext = false;
  function renderCard() {
    const n = nextEp, pic = n.backdrop_url || n.thumb_url;
    // above the card (user request 2026-11-17): how many episodes of this season are still to come
    nextCard.innerHTML = `${n.season_left && n.season_left <= 2 ? `<div class="ncleft">${n.season_left === 1 ? "Letzte Folge" : `Noch ${n.season_left} Folgen`}</div>` : ""}<div class="nchead"><span class="nclabel">Als Nächstes in <b id="nccount"></b></span><button type="button" class="ncclose">✕ Schließen</button></div>
      <div class="ncbox"><div class="ncthumb" style="${pic ? `background-image:url('${pic}')` : ""}"><i>⏭</i><svg class="ncring" viewBox="0 0 84 84"><circle cx="42" cy="42" r="38"/><circle class="ncarc" cx="42" cy="42" r="38" stroke-dasharray="${RING.toFixed(1)}" stroke-dashoffset="${RING.toFixed(1)}" transform="rotate(-90 42 42)"/></svg></div>
      <div class="nctext"><small>${esc(item.show ? item.show.title : "")}</small><b>S${n.season_number}:F${epNum(n)} ${esc(n.title)}</b><span>${n.content_rating ? `<em class="fsk">${esc(String(n.content_rating).replace(/^(\d+)(?: \((?:DE|AT)\))?$/, "FSK $1"))}</em>` : ""}${n.duration ? Math.round(n.duration / 60) + " Min." : ""}</span></div></div>`;
    nextCard.querySelector(".ncclose").onclick = e => { e.stopPropagation(); cardClosed = true; nextCard.hidden = true; };
  }
  async function goNext() {
    if (goingNext || !nextEp) return; goingNext = true;
    await api(`/items/${itemId}/progress`, {method: "POST", body: {position: duration, duration, watched: true, session_id: sessionId}}).catch(() => {}); try { localStorage.setItem("laterna.watchedChanged", String(Date.now())); } catch (e) {}
    location.href = `/play/${nextEp.id}`;
  }
  function updateSkip() {
    const seg = (item && item.segments) || {}, t = cur();
    const inSeg = s => s && t >= s.start - 0.5 && t < s.end - 1;
    let label = null, act = null, card = false;
    if (inSeg(seg.recap)) { label = "Zusammenfassung überspringen"; act = () => doSeek(seg.recap.end); }
    else if (inSeg(seg.intro)) { label = "Intro überspringen"; act = () => doSeek(seg.intro.end); }
    else if (nextEp && duration && !cardClosed && t >= (seg.credits ? Math.min(seg.credits.start - 0.5, duration - NEXT_COUNT) : duration - NEXT_EARLY) && t < duration - 0.3) {
      card = true;
      if (cardFor !== nextEp.id) { cardFor = nextEp.id; renderCard(); }
      if (cardFrom === null || t < cardFrom) { cardFrom = t; cardLen = seg.credits && !seg.credits.estimated ? Math.max(1, Math.min(NEXT_COUNT, duration - t)) : Math.max(1, duration - t); }
      const left = cardLen - (t - cardFrom), c = document.getElementById("nccount"), arc = nextCard.querySelector(".ncarc");
      if (c) c.textContent = Math.max(0, Math.ceil(left));
      if (arc) arc.setAttribute("stroke-dashoffset", (RING * Math.max(0, left) / cardLen).toFixed(1));
      if (left <= 0 && !video.paused) goNext();
    } else if (!nextEp && seg.credits && t >= seg.credits.start - 0.5 && t < duration - 1) {
      label = "Abspann überspringen";
      act = async () => { ended = true; await api(`/items/${itemId}/progress`, {method: "POST", body: {position: duration, duration, watched: true, session_id: sessionId}}).catch(() => {}); try { localStorage.setItem("laterna.watchedChanged", String(Date.now())); } catch (e) {} leaveBack(); };
    }
    if (!card) cardFrom = null;
    skipAction = act; skipBtn.textContent = label || ""; skipBtn.hidden = !label || inTrailer;
    nextCard.hidden = !card || inTrailer;
  }
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  nextCard.onclick = e => { if (!e.target.closest(".ncclose")) goNext(); };
  skipBtn.onclick = () => skipAction && skipAction();
  video.addEventListener("timeupdate", updateSkip);
  // "Endet um 17:42" like the TV app (counts from now, so it moves on while paused)
  const tend = $("#tend");
  const updEnd = () => { if (!duration || inTrailer) { tend.textContent = ""; return; } const e = new Date(Date.now() + Math.max(0, duration - cur()) * 1000);
    tend.textContent = "Endet um " + e.getHours() + ":" + String(e.getMinutes()).padStart(2, "0"); };
  video.addEventListener("timeupdate", updEnd); setInterval(updEnd, 15000);
  $("#btnrestart").onclick = () => doSeek(0);
  document.addEventListener("keydown", e => { if (e.key === "Enter" && !nextCard.hidden && !["SELECT", "INPUT", "BUTTON"].includes(e.target.tagName)) { e.preventDefault(); goNext(); } });
  document.addEventListener("keydown", e => { if (e.key === "Enter" && !skipBtn.hidden && !["SELECT", "INPUT", "BUTTON"].includes(e.target.tagName)) { e.preventDefault(); skipBtn.onclick(); } });
  // Bildschirmsperre (Handy/Tablet): nothing reacts to touches; double tap shows a slider, sliding it to the right unlocks
  const lockBtn = $("#btnlock"), lockOv = $("#lockov"), unlockBar = $("#unlock"), knob = $("#ulknob"), fill = $("#ulfill"), lockHint = $("#lockhint");
  let locked = false, lastTap = 0, hideUnlock, hideHint;
  const touchDevice = matchMedia("(pointer: coarse)").matches || "ontouchstart" in window;
  const bridge = () => { try { return window.LaternaAndroid || (window.parent !== window && window.parent.LaternaAndroid) || null; } catch (e) { return null; } };
  lockBtn.hidden = !touchDevice;
  const setKnob = x => { knob.style.transform = `translateX(${x}px)`; fill.style.width = (x + knob.offsetWidth) + "px"; };
  const showHint = () => { lockHint.classList.add("show"); clearTimeout(hideHint); hideHint = setTimeout(() => lockHint.classList.remove("show"), 2500); };
  const lock = on => {
    locked = on; lockOv.hidden = !on; unlockBar.hidden = true; player.classList.toggle("locked", on);
    const b = bridge(); if (b && b.setLocked) b.setLocked(on);
    if (on) { player.classList.add("idle"); showHint(); } else wake();
  };
  lockBtn.onclick = e => { e.stopPropagation(); lock(true); };
  lockOv.addEventListener("touchend", e => {
    if (e.target.closest("#unlock")) return;
    e.preventDefault();
    const now = Date.now();
    if (now - lastTap < 400) { unlockBar.hidden = false; setKnob(0); clearTimeout(hideUnlock); hideUnlock = setTimeout(() => { unlockBar.hidden = true; }, 5000); lastTap = 0; }
    else { lastTap = now; if (unlockBar.hidden) showHint(); }
  });
  lockOv.addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); });
  let dragX = null;
  knob.addEventListener("touchstart", e => { dragX = e.touches[0].clientX; clearTimeout(hideUnlock); e.preventDefault(); }, {passive: false});
  knob.addEventListener("touchmove", e => {
    if (dragX === null) return; e.preventDefault();
    const max = unlockBar.clientWidth - knob.offsetWidth - 8;
    const x = Math.max(0, Math.min(max, e.touches[0].clientX - dragX)); setKnob(x);
    if (x >= max) { dragX = null; lock(false); }
  }, {passive: false});
  knob.addEventListener("touchend", () => { if (dragX === null) return; dragX = null; setKnob(0); hideUnlock = setTimeout(() => { unlockBar.hidden = true; }, 3000); });
  // while locked no key or gesture may control the player (the Android back button is blocked by the app)
  document.addEventListener("keydown", e => { if (locked) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);

  // Handy/Tablet: one tap shows or hides the controls, two quick taps play/pause (like the offline player of the app)
  if (touchDevice) {
    let wasIdle = false, tapTimer = 0;
    video.style.touchAction = "manipulation";  // no zoom on double tap
    video.addEventListener("touchstart", () => { wasIdle = player.classList.contains("idle"); }, {passive: true});  // before wake() shows them
    video.onclick = () => {
      if (locked) return;
      if (tapTimer) { clearTimeout(tapTimer); tapTimer = 0; $("#btnplay").onclick(); wake(); return; }
      const idleBefore = wasIdle;
      tapTimer = setTimeout(() => { tapTimer = 0; if (!idleBefore) { clearTimeout(idleTimer); player.classList.add("idle"); } else wake(); }, 280);
    };
  }
  // preview while seeking (drag on the bar, on a computer also when the mouse is over it): a still frame of that spot from the server
  const prev = document.createElement("div"); prev.className = "seekprev"; prev.hidden = true;
  prev.innerHTML = `<img alt=""><span></span>`; seek.parentNode.style.position = "relative"; seek.parentNode.appendChild(prev);
  let prevT = -1;
  const showPrev = frac => {
    if (inTrailer || !duration) return;
    frac = Math.max(0, Math.min(1, frac));
    const t = frac * duration, step = Math.round(t / 10) * 10, r = seek.getBoundingClientRect(), pr = seek.parentNode.getBoundingClientRect();
    if (step !== prevT) { prevT = step; prev.querySelector("img").src = `/api/items/${itemId}/frame?t=${step}&w=480`; }
    prev.querySelector("span").textContent = fmt(t);
    prev.hidden = false;
    const w = prev.offsetWidth || 200, x = r.left - pr.left + frac * r.width - w / 2;
    prev.style.left = Math.max(0, Math.min(pr.width - w, x)) + "px";
  };
  const hidePrev = () => { prev.hidden = true; };
  seek.addEventListener("input", () => showPrev(seek.value / 1000));
  seek.addEventListener("change", hidePrev);
  seek.addEventListener("touchend", hidePrev);
  seek.addEventListener("mousemove", e => { if (e.buttons) return; const r = seek.getBoundingClientRect(); showPrev((e.clientX - r.left) / r.width); });
  seek.addEventListener("mouseleave", () => { if (!seeking) hidePrev(); });
  const wake = () => { if (locked) return; player.classList.remove("idle"); clearTimeout(idleTimer); idleTimer = setTimeout(() => !video.paused && player.classList.add("idle"), 3000); };
  ["mousemove", "touchstart", "keydown"].forEach(ev => document.addEventListener(ev, wake));
  window.addEventListener("beforeunload", saveNow);
  window.addEventListener("pagehide", saveNow);
  wake();
  init().catch(e => { $("#perror").textContent = e.message; $("#perror").hidden = false; });
})();
