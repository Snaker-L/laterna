/* Laterna web UI: small page router fetching the JSON API. */
const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function api(path, opts = {}) {
  const r = await fetch("/api" + path, {headers: {"Content-Type": "application/json"}, ...opts,
    body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body});
  if (r.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname); throw new Error("401"); }
  if (!r.ok) { let msg = r.statusText; try { msg = (await r.json()).detail || msg; } catch {} throw new Error(msg); }
  return r.status === 204 ? null : r.json();
}

function fmtDur(sec) {
  if (!sec) return "";
  const m = Math.round(sec / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
}
function fmtBytes(b) { if (!b) return ""; const u = ["B","KB","MB","GB","TB"]; let i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return b.toFixed(i ? 1 : 0) + " " + u[i]; }
function fmtDate(ts) { return ts ? new Date(ts * 1000).toLocaleString("de-AT") : "–"; }
const typeIcon = t => ({movie: "🎬", show: "📺", season: "📺", episode: "▶", artist: "🎤", album: "💿", track: "♪", folder: "📁", photo: "🖼", video: "🎞"})[t] || "🎞";
const LIB_TYPES = {movie: "Filme", tv: "Serien", music: "Musik", photo: "Fotos", other: "Andere Videos"};
// age rating as shown everywhere: a bare number is a German/Austrian rating -> "FSK 16"; "16 (US)" stays as it is
const fskLabel = cr => String(cr || "").replace(/^(\d+(?:–\d+)?)(?: \((?:DE|AT)\))?$/, "FSK $1");
const fskOf = it => it.rating_range || it.content_rating;  // shows: the span of their seasons, if they differ
const libIcon = t => ({movie: "🎬", tv: "📺", music: "🎵", photo: "📷", other: "🎞"})[t] || "🎞";
const LIBICONS = [["movie","Film"],["tv","Serie"],["music","Musik"],["photo","Foto"],["other","Video"],["comic","Comic"],["anime","Anime"],["book","Buch"],["kids","Kinder"],["game","Spiele"],["globe","Doku"],["theater","Theater"],["horror","Horror"],["heart","Favoriten"],["flame","Action"],["star","Highlights"],["upload","Upload"]];
// line icons in the style of the library dialog
const svg = (d, cls = "") => `<svg class="ico-svg ${cls}" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
const ICON = {
  movie: svg('<rect x="3" y="3" width="18" height="18" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M7 3v18M17 3v18M3 7.5h4M3 12h4M3 16.5h4M17 7.5h4M17 12h4M17 16.5h4" stroke="currentColor" stroke-width="1.5"/>'),
  tv: svg('<rect x="2.5" y="4" width="19" height="13" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 20.5h8M12 17v3.5" stroke="currentColor" stroke-width="1.5"/>'),
  music: svg('<path d="M9 18V5.5l11-2V16" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="6.5" cy="18" r="2.5" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="17.5" cy="16" r="2.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M9 9l11-2" stroke="currentColor" stroke-width="1.5"/>'),
  photo: svg('<path d="M3 8h4l1.5-2.5h7L17 8h4v11H3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><circle cx="12" cy="13.5" r="3.5" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
  other: svg('<rect x="2.5" y="6" width="13" height="12" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M15.5 10.5l6-3.5v10l-6-3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  star: svg('<path d="M12 3l2.5 5.5 6 .5-4.5 4 1.4 5.9L12 15.8 6.6 18.9 8 13 3.5 9l6-.5z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  heart: svg('<path d="M12 20s-7-4.3-9-8.3C1.3 8.3 3.4 5 6.6 5 8.8 5 10.5 6.6 12 8.6 13.5 6.6 15.2 5 17.4 5c3.2 0 5.3 3.3 3.6 6.7C19 15.7 12 20 12 20z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  book: svg('<path d="M5 4h11a2 2 0 012 2v14H7a2 2 0 00-2 2z M18 18H7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  anime: svg('<path d="M12 3l1.6 4.8L18 9.5l-4.4 1.7L12 16l-1.6-4.8L6 9.5l4.4-1.7z M18.5 14l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>'),
  rocket: svg('<path d="M14 4c3 0 6 3 6 6a9 9 0 01-5 6l-3-3a9 9 0 013-9z M8 14l-3 1-1 5 5-1 1-3 M13 9.5a1.5 1.5 0 100-3 1.5 1.5 0 000 3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  game: svg('<path d="M8 10v4M6 12h4M15 11h.01M18 13h.01M7 7h10a4 4 0 014 4l.5 4a2.5 2.5 0 01-4.6 1.5L15 15H9l-1.9 2.5A2.5 2.5 0 012.5 16L3 11a4 4 0 014-4z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  globe: svg('<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M3 12h18M12 3c2.8 2.5 2.8 15.5 0 18M12 3c-2.8 2.5-2.8 15.5 0 18" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
  flame: svg('<path d="M12 3c2.5 3.5 5 5.5 5 9a5 5 0 01-10 0c0-1.8.8-3 1.5-3.8 0 1.3.7 2.3 1.5 2.3.8 0 1-1 .8-2.5C11 6.5 11 4.8 12 3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  mask: svg('<path d="M4 7c0-1 .8-2 2-2h12c1.2 0 2 1 2 2 0 6-3.5 11-8 11S4 13 4 7z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8.5 10h.01M15.5 10h.01M9.5 13.5c1.2 1 3.8 1 5 0" fill="none" stroke="currentColor" stroke-width="1.5"/>'),
  comic: svg('<path d="M4 5h16a1 1 0 011 1v8a1 1 0 01-1 1h-7l-4 3.5V15H4a1 1 0 01-1-1V6a1 1 0 011-1z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  kids: svg('<circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M9 10.5h.01M15 10.5h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M8.8 14.3c1 1.2 5.4 1.2 6.4 0" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
  theater: svg('<path d="M4 6c0-.8.6-1.4 1.4-1.4h7c.8 0 1.4.6 1.4 1.4 0 5-2.8 9-5 9S4 11 4 6z" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M7 8.5h.01M11 8.5h.01M7.6 11.5c.9.8 2.9.8 3.8 0" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M14 8c.3-.5 1-1 2.4-1C19 7 21 9 20 12c-.6 1.8-2 3-3.3 3.4" fill="none" stroke="currentColor" stroke-width="1.4"/>'),
  horror: svg('<path d="M6 19.5V11a6 6 0 1112 0v8.5l-2-1.3-2 1.3-2-1.3-2 1.3-2-1.3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M10 10.5h.01M14 10.5h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
  upload: svg('<path d="M12 15V4M8 8l4-4 4 4M5 15v3a2 2 0 002 2h10a2 2 0 002-2v-3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'),
  list: svg('<path d="M4 6h16M6 10h12M4 14h16M6 18h12" stroke="currentColor" stroke-width="2"/>'),
  folder: svg('<path d="M3 6.5h6l2 2h10v10.5H3z" fill="currentColor" opacity=".9"/>'),
  folderadd: svg('<path d="M3 6.5h6l2 2h7v10.5H3z" fill="currentColor"/><circle cx="19" cy="6" r="3.2" fill="currentColor"/><path d="M19 4.3v3.4M17.3 6h3.4" stroke="#3a3d42" stroke-width="1.3"/>'),
  gear: svg('<path fill="currentColor" d="M19.4 13a7.6 7.6 0 000-2l2-1.6-2-3.4-2.4 1a7.4 7.4 0 00-1.7-1L15 3.5h-4l-.4 2.5a7.4 7.4 0 00-1.7 1l-2.4-1-2 3.4L6.6 11a7.6 7.6 0 000 2l-2 1.6 2 3.4 2.4-1a7.4 7.4 0 001.7 1l.4 2.5h4l.4-2.5a7.4 7.4 0 001.7-1l2.4 1 2-3.4zM13 15.5a3.5 3.5 0 110-7 3.5 3.5 0 010 7z" transform="translate(-1 0)"/>'),
  pencil: svg('<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3" fill="currentColor"/>'),
  plus: svg('<path d="M12 4v16M4 12h16" stroke="currentColor" stroke-width="2.5"/>'),
  bookmark: svg('<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'),
  play: svg('<path d="M7 4.5v15l12-7.5z" fill="currentColor"/>'),
  check: svg('<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M7.5 12.3l3 3 6-6.3" fill="none" stroke="currentColor" stroke-width="1.8"/>'),
  // "Downloads": offline (struck-through cloud) + download arrow
  offline: svg('<g fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7.5 9.5a3.2 3.2 0 0 1 .3-6.2 4.3 4.3 0 0 1 8.2 1.1 2.6 2.6 0 0 1 .7 5.1" stroke="#c9b8ff"/><path d="M12 10v8M8.5 14.5L12 18l3.5-3.5M5 21h14" stroke="#5aa2ff"/><path d="M4 2.5l16 9" stroke="#ff6b6b"/></g>', "ico-color"),
  download: svg('<path d="M12 3v12M7.5 10.5L12 15l4.5-4.5M5 19h14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'),
  share: svg('<path d="M12 3v12M7.5 7.5L12 3l4.5 4.5M5 12v8h14v-8" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/>'),
  trailer: svg('<path d="M4 9.5h16v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M3.6 9.3 3 6.9a1.4 1.4 0 0 1 1-1.7l12.6-3.2a1.4 1.4 0 0 1 1.7 1l.6 2.4z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M7.4 4.6l2.4 3.4M11.8 3.5l2.4 3.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M10.3 12.3v5l4.2-2.5z" fill="currentColor"/>'),
  reel: svg('<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="7.5" r="1.8" fill="currentColor"/><circle cx="12" cy="16.5" r="1.8" fill="currentColor"/><circle cx="7.5" cy="12" r="1.8" fill="currentColor"/><circle cx="16.5" cy="12" r="1.8" fill="currentColor"/>'),
  dots: svg('<circle cx="5" cy="12" r="1.8" fill="currentColor"/><circle cx="12" cy="12" r="1.8" fill="currentColor"/><circle cx="19" cy="12" r="1.8" fill="currentColor"/>'),
};

// Poster image with fallbacks: poster -> frame grab (generated by the server) -> placeholder with title.
function artwork(item, wide = false) {
  const primary = wide ? (item.backdrop_url || item.thumb_url) : (item.poster_url || item.thumb_url);
  const ph = `<div class="ph"><span><b>${typeIcon(item.type)}</b>${esc(item.title)}</span></div>`;
  if (!primary) return ph;
  return `<img src="${primary}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph',innerHTML:this.dataset.ph}))" data-ph="${esc(`<span><b>${typeIcon(item.type)}</b>${esc(item.title)}</span>`)}">`;
}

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
// ISO 639-2 (as in the file) -> two letters, for the audio/subtitle rows
var LANG3 = {ger: "de", deu: "de", eng: "en", jpn: "ja", fre: "fr", fra: "fr", spa: "es", ita: "it", pol: "pl", hun: "hu", por: "pt", cze: "cs", ces: "cs",
  rus: "ru", chi: "zh", zho: "zh", tur: "tr", dut: "nl", nld: "nl", kor: "ko", swe: "sv", dan: "da", nor: "no", nob: "no", fin: "fi", gre: "el", ell: "el",
  ara: "ar", heb: "he", tha: "th", hin: "hi", tel: "te", tam: "ta", ukr: "uk"};
function lang2(code) { code = String(code || "").toLowerCase(); return LANG3[code] || (LANG_NAMES[code] ? code : ""); }
// detail page: all languages, more than 5 as a grid of 5 per row
function langsBlock(langs, streams) {
  var l = String(langs || "").split(",").filter(function (x) { return x; }), tracks = {};
  var guessed = {};
  (streams || []).forEach(function (s) { var c = s.type === "audio" && lang2(s.language); if (c) { tracks[c] = (tracks[c] || 0) + 1; if (s.lang_check) guessed[c] = 1; } });
  var chip = function (c) { return '<span class="langchip"' + (guessed[c] ? ' title="Sprache automatisch erkannt (Datei ohne Sprachangabe)"' : "") + '>' + flagSvg(c) + "<span>" + (LANG_NAMES[c] || c.toUpperCase()) + "</span>" +
    (tracks[c] > 1 ? '<span class="cnt" title="' + tracks[c] + ' Tonspuren">' + tracks[c] + "×</span>" : "") + "</span>"; };
  return '<span class="langchips' + (l.length > 5 ? " langgrid" : "") + '">' + l.map(chip).join("") + "</span>";
}
// audio tracks grouped by format: "Dolby TrueHD Atmos 7.1 · 4× 🇩🇪🇬🇧🇫🇷🇮🇹", "Dolby Digital 5.1 · 14× …"
function audioFormat(s) {
  var c = String(s.codec || "").toLowerCase(), p = String(s.profile || ""), title = String(s.title || "");
  var name = {truehd: "Dolby TrueHD", ac3: "Dolby Digital", eac3: "Dolby Digital Plus", dts: /MA/i.test(p) ? "DTS-HD MA" : /HRA|HR/i.test(p) ? "DTS-HD HRA" : "DTS",
    aac: "AAC", flac: "FLAC", opus: "Opus", mp3: "MP3", pcm_s16le: "PCM", pcm_s24le: "PCM", vorbis: "Vorbis"}[c] || c.toUpperCase();
  if (/atmos/i.test(title) || /atmos/i.test(p)) name += " Atmos";
  var lay = String(s.channel_layout || ""), ch = s.channels;
  var chs = /^7\.1/.test(lay) ? "7.1" : /^5\.1/.test(lay) ? "5.1" : /stereo/.test(lay) || ch === 2 ? "2.0" : /mono/.test(lay) || ch === 1 ? "1.0" : ch ? ch + "ch" : "";
  return name + (chs ? " " + chs : "");
}
function audioLine(streams) {
  var groups = [], by = {};
  (streams || []).filter(function (s) { return s.type === "audio"; }).forEach(function (s) {
    var f = audioFormat(s);
    if (!by[f]) { by[f] = {f: f, n: 0, langs: []}; groups.push(by[f]); }
    by[f].n++;
    var c = lang2(s.language); if (c && by[f].langs.indexOf(c) < 0) by[f].langs.push(c);
  });
  return '<span class="audiofmts">' + groups.map(function (g) {
    var fl = g.langs.map(function (c) { return '<span title="' + (LANG_NAMES[c] || c) + '">' + flagSvg(c) + "</span>"; }).join("");
    return '<span class="audiofmt"><b>' + esc(g.f) + "</b>" + (fl ? '<span class="fl">' + fl + "</span>" : "") + "</span>";
  }).join("") + "</span>";
}
// file info: tracks whose language tag in the file is wrong (Laterna listened to them)
function wrongTagLine(streams) {
  const name = c => LANG_NAMES[lang2(c)] || String(c || "").toUpperCase();
  const l = (streams || []).filter(s => s.type === "audio").map((s, i) => s.lang_tag ? `Tonspur ${i + 1}: ${name(s.language)}${langTagNote(s, name)}` : "").filter(Boolean);
  return l.length ? `<div class="hint">${l.map(esc).join("<br>")}</div>` : "";
}
// shows/seasons: formats over all episodes, counted in episodes ("Dolby Digital 5.1 · 236 Folgen")
// shows/seasons: resolutions over all episodes, most common first ("4K / 1080p (hevc)")
// resolution class by width first: widescreen films are stored without black bars (3840x1600 is 4K, 1920x800 is 1080p)
function resLabel(w, h) {
  w = w || 0; h = h || 0;
  if (w >= 3200 || h >= 2000) return "4K Ultra HD";
  if (w >= 1800 || h >= 1000) return "Full HD";
  if (w >= 1200 || h >= 700) return "HD";
  return "SD";
}
function episodeVideo(eps) {
  // per resolution with its codec(s), most common first: "4K (hevc) / 1080p (h264)"
  var label = resLabel, res = {}, order = [];
  eps.forEach(function (e) {
    var r = label(e.width, e.height);
    if (!res[r]) { res[r] = {n: 0, codecs: {}}; order.push(r); }
    res[r].n++; if (e.video_codec) res[r].codecs[e.video_codec] = (res[r].codecs[e.video_codec] || 0) + 1;
  });
  order.sort(function (a, b) { return res[b].n - res[a].n; });
  return order.map(function (r) {
    var c = Object.keys(res[r].codecs).sort(function (a, b) { return res[r].codecs[b] - res[r].codecs[a]; });
    return '<span title="' + esc(c.join(", ")) + '">' + esc(r) + "</span>";  // codec only as hover hint
  }).join(" / ");
}
function audioLineEpisodes(eps) {
  var groups = [], by = {};
  (eps || []).forEach(function (tracks) {
    var seen = {};
    tracks.forEach(function (s) {
      var f = audioFormat(s);
      if (!by[f]) { by[f] = {f: f, n: 0, langs: []}; groups.push(by[f]); }
      if (!seen[f]) { by[f].n++; seen[f] = 1; }
      var c = lang2(s.language); if (c && by[f].langs.indexOf(c) < 0) by[f].langs.push(c);
    });
  });
  groups.sort(function (a, b) { return b.n - a.n; });
  return '<span class="audiofmts">' + groups.map(function (g) {
    var fl = g.langs.map(function (c) { return '<span title="' + (LANG_NAMES[c] || c) + '">' + flagSvg(c) + "</span>"; }).join("");
    return '<span class="audiofmt"><b>' + esc(g.f) + '</b>' + (fl ? '<span class="fl">' + fl + "</span>" : "") + "</span>";
  }).join("") + "</span>";
}
function subsLine(streams) {
  var seen = [], h = [];
  (streams || []).filter(function (s) { return s.type === "subtitle"; }).forEach(function (s) {
    var c = lang2(s.language), key = c || s.language || "?";
    if (seen.indexOf(key) >= 0) return; seen.push(key);
    h.push(c ? '<span class="langchip"' + (s.lang_check ? ' title="Sprache automatisch erkannt (Datei ohne Sprachangabe)"' : "") + '>' + flagSvg(c) + "<span>" + LANG_NAMES[c] + "</span></span>" : '<span class="langchip"><span>' + esc(s.language || "unbekannt") + "</span></span>");
  });
  return '<span class="langchips">' + h.join("") + "</span>";
}
function flagsHtml(langs) {
  var l = String(langs || "").split(",").filter(function (x) { return x; });
  if (!l.length) return "";
  var h = "";
  for (var i = 0; i < Math.min(3, l.length); i++) h += flagSvg(l[i]);
  if (l.length > 3) h += '<span class="flagmore">+' + (l.length - 3) + "</span>";
  return '<div class="flags" title="Tonspuren: ' + l.join(", ").toUpperCase() + '">' + h + "</div>";
}

// Detailseite: Dreieck + was fehlt (Staffeln/Folgen bzw. Alben/Titel); lange Listen aufklappbar
function missingBlock(d) {
  if (!d) return "";
  const icon = incompleteHtml(d).replace('class="incomplete"', 'class="incomplete inline"');
  const lines = (d.missing || []).map(esc);
  if (d.more) lines.push(`… und ${d.more} weitere`);
  return `<div class="dlangs dmissing"><span class="muted noc">${icon}</span><div>
    <b>Unvollständig</b> – ${d.have} von ${d.want} ${esc(d.unit)}${lines.length ? ` · fehlt: ${lines.join(" · ")}` : ""}</div></div>`;
}

// gelbes Warndreieck: laut Sonarr/Lidarr fehlen Folgen bzw. Titel
function incompleteHtml(x) {
  const t = `Unvollständig: ${x.have} von ${x.want} ${x.unit} vorhanden`;
  return `<div class="incomplete" title="${t}" aria-label="${t}"><svg viewBox="0 0 24 22" aria-hidden="true"><path d="M12 1.5 23 20.5H1z" fill="#f5c518" stroke="#000" stroke-opacity=".55" stroke-width="1.2" stroke-linejoin="round"/><rect x="10.8" y="7.5" width="2.4" height="7.2" rx="1.1" fill="#111"/><circle cx="12" cy="17.4" r="1.35" fill="#111"/></svg></div>`;
}

function card(item, opts = {}) {
  const wide = opts.wide || item.type === "episode" || item.type === "video";
  const square = ["artist", "album", "photo", "folder", "track"].includes(item.type);
  const playable = ["episode", "movie", "video"].includes(item.type);
  let link = playable && (opts.play || item.type === "video") ? `/play/${item.id}` : `/item/${item.id}`;
  if (item.type === "track") link = `/item/${item.parent_id}`;
  if (item.type === "photo") link = `#photo-${item.id}`;
  const p = item.progress;
  const pct = p && !p.watched && item.duration ? Math.min(100, p.position / item.duration * 100) : 0;
  const sub = item.type === "episode"
    ? `${item.show ? esc(item.show.title) + " · " : ""}S${item.season_number} E${epNum(item)}`
    : item.type === "album" ? [item.artist ? esc(item.artist.title) : null, item.year].filter(Boolean).join(" · ")
    : item.type === "artist" ? "Künstler" : item.type === "folder" ? "Ordner" : item.type === "track" ? "Titel" : item.type === "photo" ? ""
    : item.csub_override ? esc(item.csub_override)
    : item.type === "video" ? fmtDur(item.duration)
    : item.type === "show" && item.season_count ? `${item.season_count} Staffel${item.season_count === 1 ? "" : "n"}`
    : [item.year, item.type === "show" ? "Serie" : null, item.rating ? "★ " + item.rating.toFixed(1) : null].filter(Boolean).join(" · ");
  return `<a class="card ${wide ? "wide" : ""} ${square ? "square" : ""} t-${item.type}" href="${link}" data-item="${item.id}" ${opts.play ? "data-noseen" : ""} ${item.type === "photo" ? `data-photo="${item.id}"` : ""}>
    <div class="poster">${artwork(item, wide)}
      ${playable ? `<div class="play"><i>▶</i></div>` : ""}
      ${opts.play ? "" : seenBadge(item)}
      ${fskOf(item) && ["movie", "show", "season"].includes(item.type) ? `<div class="fskc">${esc(fskLabel(fskOf(item)))}</div>` : ""}
      ${["movie", "show", "season", "episode", "video"].includes(item.type) ? flagsHtml(item.audio_langs) : ""}
      ${["show", "season"].includes(item.type) && item.episode_count ? `<div class="ubadge" title="${item.episode_count} Folge${item.episode_count === 1 ? "" : "n"}">${item.episode_count}</div>` : ""}
      ${pct ? `<div class="bar"><i style="width:${pct}%"></i></div>` : ""}
      ${item.incomplete ? incompleteHtml(item.incomplete) : ""}
    </div>
    <div class="ctitle" title="${esc(item.title)}">${esc(item.title)}</div>
    <div class="csub">${sub || "&nbsp;"}</div></a>`;
}

// one symbol at the top centre of a poster (user wish 2026-11-21, instead of the tick at the top right):
// ✓ = fully watched, eye = started / some episodes watched
function seenBadge(item) {
  let tip = "", full = false;
  if (["show", "season"].includes(item.type)) {
    const n = item.episode_count || 0, seen = n - (item.unwatched_count || 0);
    if (!n || seen <= 0) return "";
    full = seen >= n; tip = full ? "Alle Folgen gesehen" : `${seen} von ${n} Folgen gesehen`;
  } else if (["movie", "video", "episode"].includes(item.type)) {
    const p = item.progress;
    if (!p || !(p.watched || p.position > 30)) return "";
    full = !!p.watched; tip = full ? "Gesehen" : "Angefangen";
  } else return "";
  if (full) return `<div class="seenc full" title="${tip}">✓</div>`;
  return `<div class="seenc" title="${tip}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg></div>`;
}

function section(title, items, opts = {}) {
  if (!items || !items.length) return "";
  // Netflix layout: films and series in the rows as landscape tiles with their backdrop (like the original), grids stay posters
  const landscape = document.body.dataset.skin === "netflix";
  return `<h2>${esc(title)}${opts.more ? `<a class="more" href="${opts.more}">Alle anzeigen ›</a>` : ""}</h2><div class="hscroll">${items.map(i => card(i, landscape && ["movie", "show", "season"].includes(i.type) ? {...opts, wide: true} : opts)).join("")}</div>`;
}

// home rows "Sender"/"Studios"/"Genre": one tile per network, studio or genre (logo from TMDB, name as fallback), links to /sender|/studio|/genre?name=
function tileRow(title, tiles, path, noun) {
  if (!tiles || !tiles.length) return "";
  return `<h2 class="th">${esc(title)}</h2><div class="hscroll netrow">${tiles.map(n => `<a class="nettile ${n.logo ? "" : "nologo"}" href="${path}?name=${encodeURIComponent(n.name)}" title="${esc(n.name)} · ${n.count} ${noun}${n.count === 1 ? "" : (noun === "Titel" ? "" : "n")}">
    ${n.logo ? `<img src="${n.logo}" alt="${esc(n.name)}" loading="lazy">` : ""}<span class="nname">${esc(n.name)}</span><span class="ncount">${n.count}</span></a>`).join("")}</div>`;
}
// all titles of one network or studio (tile on the home page)
async function labelPage(app, kind, emptyText) {
  const name = new URLSearchParams(location.search).get("name") || "";
  const items = await api(`/${kind}?name=` + encodeURIComponent(name));
  document.title = name + " – " + document.title;
  app.innerHTML = `<div class="toolbar"><h1>${esc(name)}</h1><span class="muted">${items.length} Titel</span></div>`
    + (items.length ? `<div class="grid">${items.map(i => card(i)).join("")}</div>` : `<div class="empty"><b>📡</b>${emptyText}</div>`);
}
function bindNetworkRow(app) {  // broken/missing logo -> show the name instead
  app.querySelectorAll(".nettile img").forEach(im => im.addEventListener("error", () => im.closest(".nettile").classList.add("nologo")));
}

function heroBanner(items) {
  if (!items || !items.length) return "";
  const fresh = Date.now() / 1000 - 14 * 86400;  // "Neu" for titles added in the last two weeks
  const slides = items.map((it, i) => {
    const facts = [fskOf(it) ? `<span class="fsk">${esc(fskLabel(fskOf(it)))}</span>` : "", it.year,
      esc((it.genres || "").split(",").map(s => s.trim()).filter(Boolean).slice(0, 3).join(", ")), it.rating ? "★ " + it.rating.toFixed(1) : ""].filter(Boolean).join(" · ");
    return `<div class="slide ${i ? "" : "on"}" data-i="${i}" style="background-image:url('${it.backdrop_url || it.thumb_url}');--poster:url('${it.poster_url || it.backdrop_url || it.thumb_url}')">
    <div class="text"><div class="kicker">${it.added_at > fresh ? `<span class="tag">Neu</span>` : ""}${it.type === "show" ? "Serie" : "Film"}</div><h1>${esc(it.title)}</h1>
    <div class="facts">${facts}</div><p>${esc(it.overview || "")}</p>
    <div class="row"><a href="${it.type === "movie" ? "/play/" + it.id : "/item/" + it.id}"><button class="primary">▶ ${it.type === "movie" ? "Abspielen" : "Ansehen"}</button></a><a href="/item/${it.id}"><button>Details</button></a></div></div></div>`;
  }).join("");
  const nav = items.length > 1 ? `<button class="arrow l" data-d="-1" aria-label="Zurück">‹</button><button class="arrow r" data-d="1" aria-label="Weiter">›</button>
    <div class="dots">${items.map((_, i) => `<i class="${i ? "" : "on"}" data-i="${i}"></i>`).join("")}</div>` : "";
  return `<div class="herobox" id="hero">${slides}${nav}</div>`;
}
// Joyn layout: the colours of the page come from the artwork shown in the banner (a blurred copy behind the page)
function heroAmbient(slide) { if (slide) document.documentElement.style.setProperty("--heroimg", slide.style.backgroundImage || "none"); }
function bindHero() {
  const h = $("#hero"); if (!h) return;
  const slides = h.querySelectorAll(".slide"), dots = h.querySelectorAll(".dots i");
  heroAmbient(slides[0]);
  if (slides.length < 2) return;
  let cur = 0, timer;
  const show = i => { cur = (i + slides.length) % slides.length; slides.forEach((s, j) => s.classList.toggle("on", j === cur)); dots.forEach((d, j) => d.classList.toggle("on", j === cur)); heroAmbient(slides[cur]); };
  const start = () => { clearInterval(timer); timer = setInterval(() => show(cur + 1), 8000); };
  dots.forEach(d => d.onclick = () => { show(+d.dataset.i); start(); });
  h.querySelectorAll(".arrow").forEach(a => a.onclick = () => { show(cur + +a.dataset.d); start(); });
  // keyboard: ← / → page through the banner while it is on the page (desktop app, TV browsers, keyboards)
  document.addEventListener("keydown", e => {
    if (!document.body.contains(h) || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    const inHero = !document.activeElement || document.activeElement === document.body || h.contains(document.activeElement);
    if (!inHero) return;  // focus elsewhere (rows, menu): the arrows move there as usual
    if (e.key === "ArrowLeft") {  // ← goes into the menu (user wish 2026-11-19: no longer locked in the banner); the banner pages with → / arrows / dots
      const menu = [...document.querySelectorAll("#sidebar .sidenav a")].filter(a => a.offsetParent), target = menu.find(a => a.classList.contains("active")) || menu[0];
      if (target) { e.preventDefault(); target.focus(); return; }
      show(cur - 1); start();
    } else if (e.key === "ArrowRight") { show(cur + 1); start(); }
  });
  // swipe left/right on touch screens; vertical movement keeps scrolling the page
  let x0 = null, y0 = 0;
  h.addEventListener("touchstart", e => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, {passive: true});
  h.addEventListener("touchend", e => {
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0; x0 = null;
    if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.3) { show(cur + (dx < 0 ? 1 : -1)); start(); }
  }, {passive: true});
  start();
}

async function loadNav() {
  const nav = $("#navlibs");
  const mb = $("#menubtn");
  if (mb) mb.onclick = e => { e.stopPropagation(); document.body.classList.toggle("menuopen"); };
  const tl = $("#tablibs");  // phone tab bar: "Mediatheken" opens the drawer with the library list
  if (tl) tl.onclick = e => { e.preventDefault(); e.stopPropagation(); document.body.classList.toggle("menuopen"); };
  // tap next to the open menu (or on one of its links) closes it again
  document.addEventListener("click", e => {
    if (!document.body.classList.contains("menuopen")) return;
    const side = document.getElementById("sidebar");
    if (!side || !side.contains(e.target) || e.target.closest("a")) document.body.classList.remove("menuopen");
  });
  window.addEventListener("popstate", () => document.body.classList.remove("menuopen"));
  const sb = $("#sidebar");
  if (sb) sb.addEventListener("click", e => { if (!e.target.closest("a")) { e.stopPropagation(); document.body.classList.toggle("menuopen"); } });
  if (!nav) return;
  try {
    const libs = await api("/libraries");
    const hidden = (LATERNA.prefs && LATERNA.prefs.hidden_nav) || [];
    nav.innerHTML = libs.filter(l => !hidden.includes("lib:" + l.id)).map(l => `<a href="/library/${l.id}" class="${LATERNA.page === "library" && LATERNA.pageId === l.id ? "active" : ""}"><span class="ico">${l.icon && ICON[l.icon] ? ICON[l.icon] : libIcon(l.type)}</span>${esc(l.name)}</a>`).join("")
      || `<span class="muted" style="padding:.4em .8em;display:block;font-size:.85rem">Noch keine</span>`;
  } catch {}
  // downloads from before per-profile downloads: they go to the profile signed in now (online only, once)
  try { if (canOffline() && LaternaAndroid.claimUnowned && LATERNA.user) LaternaAndroid.claimUnowned(LATERNA.user.id); } catch (e) {}
  const dlCount = () => { try { return (JSON.parse(LaternaAndroid.offlineList()).items || []).filter(dlVisible).length; } catch (e) { return 0; } };
  if (canOffline() && (dlCount() || LATERNA.page === "downloads")) {  // phone/tablet app, only with something downloaded (or loading)
    // own entry under Start/Suche/Merkliste (not below the libraries: there it scrolled out of sight on tablets)
    const a = document.createElement("a"); a.href = "/downloads"; a.className = "navdl"; a.innerHTML = `<span class="ico">${ICON.offline}</span>Downloads`;
    const after = $('.sidenav a[href="/watchlist"]') || $('.sidenav a[href="/search"]');
    if (after) after.insertAdjacentElement("afterend", a); else nav.appendChild(a);
    if (LATERNA.page === "downloads") {
      document.querySelectorAll(".sidenav a.active,.sidefoot a.active").forEach(x => x.classList.remove("active"));
      a.classList.add("active");
    }
  }
}

const pages = {

  // Downloads of the phone/tablet app ("Offline verfügbar"), inside the normal interface: the list lives in the app
  // (LaternaAndroid.offlineList), posters come from the app too (https://appassets.laterna/dlposter/<id>).
  async downloads(app) {
    if (!canOffline()) {
      app.innerHTML = `<div class="empty"><b>${ICON.offline}</b>Downloads gibt es in der Laterna-App für Handy und Tablet.<br><a href="/settings#mobile" style="color:var(--accent)">App installieren</a></div>`;
      return;
    }
    const A = window.LaternaAndroid;
    const offline = (() => { try { return A.isOffline(); } catch (e) { return false; } })();
    const gb = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.round((b || 0) / 1e6) + " MB";
    const mins = s => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.round(s % 3600 / 60); return h ? `${h} Std. ${m} Min.` : `${m} Min.`; };
    let data = {items: []}, last = "", selecting = false, view = null;
    const sel = new Set();
    const posterImg = e => `<img src="https://appassets.laterna/dlposter/${e.id}" alt="" onerror="this.outerHTML='<div class=ph>🎬</div>'">`;
    const DLWHY = {1006: "Zu wenig Speicherplatz", 1007: "Speicher nicht verfügbar", 1001: "Datei konnte nicht gespeichert werden", 1004: "Verbindung unterbrochen", 1008: "Download konnte nicht fortgesetzt werden", 404: "Auf dem Server nicht mehr vorhanden"};
    const errTxt = e => String(e.error || "Fehler").replace(/\(Fehler (\d+)\)$/, (m, n) => DLWHY[n] ? `(Fehler ${n} – ${DLWHY[n]})` : m);  // auch ältere Einträge ohne Grund
    const stateOf = e => e.state === "done" ? {done: true} : e.state === "error" ? {err: errTxt(e)}
      : e.state === "preparing" ? {pct: e.server_state === "running" ? e.progress || 0 : 0, txt: e.server_state === "running" ? "Wird vorbereitet" : "Wartet auf Server"}
      : {pct: e.progress || 0, txt: e.paused === "wlan" ? "Wartet auf WLAN" : e.paused ? "Wartet auf Netz" : "Lädt"};
    const ring = p => `<svg class="ring" viewBox="0 0 40 40"><circle cx="20" cy="20" r="16" fill="none" stroke="#ffffff30" stroke-width="4"/><circle cx="20" cy="20" r="16" fill="none" stroke="#8ab4ff" stroke-width="4" stroke-linecap="round" stroke-dasharray="${(p / 100 * 100.5).toFixed(1)} 100.5" transform="rotate(-90 20 20)"/></svg>`;
    const shade = st => st.done ? "" : st.err ? `<div class="shade err">⚠️<span>Fehler</span></div>` : `<div class="shade">${ring(st.pct)}<span>${st.txt}${st.pct ? " · " + Math.round(st.pct) + " %" : ""}</span></div>`;
    // Qualität tauschen (App ab 1.0.81, nur mit Server): neue Version lädt im Hintergrund, die bisherige bleibt abspielbar
    const canSwitch = () => !!A.offlineSwitch && !offline;
    const qTxt = e => e.quality ? ` · ${e.quality}p` : "";
    const swapTxt = e => { const n = e.next; if (!n) return "";
      return n.state === "error" ? ` · ⚠️ ${n.quality}p: ${esc(errTxt(n))}` : ` · → ${n.quality}p ${n.state === "downloading" ? `lädt ${Math.round(n.progress || 0)} %` : n.server_state === "running" ? `wird vorbereitet ${Math.round(n.progress || 0)} %` : "wartet auf Server"}`; };
    const switchDialog = ids => {
      const list = data.items.filter(e => ids.includes(e.id) && e.state === "done");
      if (!list.length) { toast("Nur fertige Downloads lassen sich tauschen"); return; }
      const n = q => list.filter(e => String(e.quality || "720") !== q).length;
      const m = modal(`<h2>Qualität ändern</h2><p class="muted">${list.length === 1 ? "1 Download" : list.length + " Downloads"} · ${gb(list.reduce((a, e) => a + (e.size || 0), 0))}</p>
        <p>Die neue Version wird im Hintergrund geladen. Bis sie fertig ist, bleibt die bisherige auf dem Gerät und lässt sich weiter abspielen – danach wird sie gelöscht.</p>
        <div class="row" style="flex-wrap:wrap;gap:.5em;margin-top:1em">
          <button class="primary" data-q="720" ${n("720") ? "" : "disabled"}>720p – braucht weniger Platz${n("720") && n("720") < list.length ? ` (${n("720")})` : ""}</button>
          <button class="primary" data-q="1080" ${n("1080") ? "" : "disabled"}>1080p – schärfer${n("1080") && n("1080") < list.length ? ` (${n("1080")})` : ""}</button>
          <button id="swx">Abbrechen</button></div>`);
      m.querySelector("#swx").onclick = () => m.remove();
      m.querySelectorAll("[data-q]").forEach(b => b.onclick = () => {
        const k = A.offlineSwitch(list.map(e => e.id).join(","), b.dataset.q);
        m.remove();
        toast(k ? `${k === 1 ? "1 Download wird" : k + " Downloads werden"} auf ${b.dataset.q}p getauscht` : `Schon in ${b.dataset.q}p`);
        selecting = false; sel.clear(); render(true);
      });
    };
    const watchedBar = e => e.state === "done" && e.duration && (e.pos > 30 || e.watched) ? `<div class="bar"><i style="width:${e.watched ? 100 : Math.min(100, e.pos / e.duration * 100)}%"></i></div>` : "";
    const shows = () => {
      const m = {};
      data.items.filter(e => e.kind === "episode").forEach(e => (m[e.show || "Serien"] = m[e.show || "Serien"] || []).push(e));
      Object.values(m).forEach(l => l.sort((a, b) => (a.subtitle || "").localeCompare(b.subtitle || "")));
      return m;
    };
    const movieCard = e => {
      const st = stateOf(e), on = sel.has(e.id);
      return `<button class="dlcard ${on ? "sel" : ""}" data-movie="${e.id}">${selecting ? `<span class="chk">${on ? "✓" : ""}</span>` : ""}
        <div class="dlposter">${posterImg(e)}${shade(st)}${e.watched ? `<span class="badge ok">✓</span>` : ""}${watchedBar(e)}</div>
        <div class="t">${esc(e.title)}</div><div class="s">${st.done ? mins(e.duration) + " · " + gb(e.size) + qTxt(e) + swapTxt(e) : st.err ? "Fehler – antippen" : esc(st.txt)}</div></button>`;
    };
    const showCard = (name, eps) => {
      const done = eps.filter(e => e.state === "done").length, busy = eps.filter(e => e.state === "preparing" || e.state === "downloading");
      const pct = busy.length ? busy.reduce((n, e) => n + (stateOf(e).pct || 0), 0) / busy.length : 0;
      const on = eps.every(e => sel.has(e.id));
      return `<button class="dlcard ${selecting && on ? "sel" : ""}" data-show="${esc(name)}">${selecting ? `<span class="chk">${on ? "✓" : ""}</span>` : ""}
        <div class="dlposter">${posterImg(eps[0])}${busy.length ? `<div class="shade">${ring(pct)}<span>${busy.length} von ${eps.length} laden</span></div>` : ""}<span class="badge">${eps.length}</span></div>
        <div class="t">${esc(name)}</div><div class="s">${done} Folge${done === 1 ? "" : "n"} bereit</div></button>`;
    };
    const head = () => `<div class="toolbar"><h1>Downloads</h1><span class="muted">${data.items.length ? data.items.length + (data.items.length === 1 ? " Titel" : " Titel") : ""}</span><span style="flex:1"></span>
      ${data.items.length ? `<button id="dlsel" class="${selecting ? "primary" : ""}">${selecting ? "Fertig" : "Auswählen"}</button>` : ""}</div>`;
    const foot = () => `<div class="dlfoot"><label><input type="checkbox" id="dlwifi" ${data.wifi_only ? "checked" : ""}> Nur über WLAN herunterladen</label>${A.setAutoDelete ? `<label title="Eine Folge oder ein Film, den du bis zum Ende geschaut hast, wird danach vom Gerät gelöscht. Gesehen bleibt gesehen."><input type="checkbox" id="dlauto" ${data.auto_delete ? "checked" : ""}> Gesehene Downloads automatisch löschen</label>` : ""}${data.free ? `<span>Frei auf dem Gerät: ${gb(data.free)}</span>` : ""}${orphanBox()}</div>`;
    // Downloads aus einer früheren Datenbank (nach einem Neuaufbau keinem Titel oder Profil mehr zugeordnet): nur hier löschbar
    const orphanBox = () => {
      if (!A.orphanInfo) return "";
      let o = {count: 0, size: 0};
      try { o = JSON.parse(A.orphanInfo()); } catch (e) {}
      return o.count ? `<button class="danger" id="dlorph" data-n="${o.count}" data-size="${o.size}" title="Diese Downloads stammen aus einer früheren Laterna-Datenbank und gehören keinem Titel oder Profil mehr. Wer einen davon behalten will, speichert den Titel einfach wieder offline – dann ohne neues Herunterladen.">Alte Downloads entfernen (${o.count} · ${gb(o.size)})</button>` : "";
    };
    const overview = () => {
      const movies = data.items.filter(e => e.kind !== "episode").sort((a, b) => a.title.localeCompare(b.title));
      const sh = shows(), names = Object.keys(sh).sort();
      if (!data.items.length) return `<div class="empty"><b>${ICON.offline}</b>${offline ? "Auf diesem Gerät ist noch nichts gespeichert." : "Noch nichts heruntergeladen."}<br>Bei einem Film oder einer Serie auf <b style="display:inline;font-size:inherit">⤓ Offline verfügbar</b> tippen – dann kannst du hier auch ohne Internet schauen.</div>` + foot();
      let h = "";
      if (movies.length) h += `<h2 class="dlh">Filme <small>${movies.length}</small></h2><div class="dlgrid">${movies.map(movieCard).join("")}</div>`;
      if (names.length) h += `<h2 class="dlh">Serien <small>${names.length}</small></h2><div class="dlgrid">${names.map(n => showCard(n, sh[n])).join("")}</div>`;
      return h + foot();
    };
    const epRow = e => {
      const st = stateOf(e), se = (e.subtitle || "").split(" · ").pop();
      const status = st.done ? (e.watched ? "✓ Gesehen" : e.pos > 30 ? `Noch ${mins(e.duration - e.pos)}` : mins(e.duration)) + qTxt(e) + swapTxt(e) : st.err ? esc(st.err) : `${st.txt} … ${Math.round(st.pct)} %`;
      if (selecting) return `<div class="dlep ${sel.has(e.id) ? "sel" : ""}" data-pick="${e.id}"><span class="cb">${sel.has(e.id) ? "✓" : ""}</span><span class="n">${esc(se)}</span><div class="info"><div class="tt">${esc(e.title)}</div><div class="st">${status}</div></div></div>`;
      return `<div class="dlep"><span class="n">${esc(se)}</span><div class="info"><div class="tt">${esc(e.title)}</div><div class="st ${st.err ? "err" : ""}">${status}</div>${!st.done && !st.err ? `<div class="pb"><i style="width:${st.pct}%"></i></div>` : ""}</div>
        ${st.done ? `<button class="playb" data-play="${e.id}" title="Abspielen">▶</button>` : st.err ? `<button class="retry" data-retry="${e.id}">Nochmal</button>` : ""}
        <button class="x" data-del="${e.id}" title="Löschen">✕</button></div>`;
    };
    const showPage = name => {
      const eps = shows()[name] || [];
      if (!eps.length) { view = null; return overview(); }
      const size = eps.reduce((n, e) => n + (e.size || 0), 0), all = eps.every(e => sel.has(e.id));
      return `<button class="dlback" id="dlback">‹ Alle Downloads</button>
        <div class="dlshowhead"><div class="dlposter">${posterImg(eps[0])}</div><div><h2>${esc(name)}</h2><div class="muted">${eps.length} Folge${eps.length === 1 ? "" : "n"} · ${gb(size)}</div></div></div>
        <h2 class="dlh">Folgen${canSwitch() && !selecting ? `<button class="act" id="dlswshow">Qualität ändern</button>` : ""}<button class="act" id="dlallshow">${selecting ? (all ? "Keine auswählen" : "Alle auswählen") : "Alle löschen"}</button></h2>
        ${eps.map(epRow).join("")}`;
    };
    app.innerHTML = `<div class="dlpage"><div id="dlhead"></div><div id="dlmain"></div>
      <div class="dlselbar" id="dlselbar" hidden><span id="dlselinfo">0 ausgewählt</span><button id="dlselw">Gesehene</button><button id="dlsela">Alle</button><button id="dlselq" hidden>Qualität</button><button class="del" id="dlseld">Löschen</button></div></div>`;
    const root = app.querySelector(".dlpage"), main = root.querySelector("#dlmain");
    const render = force => {
      try { data = JSON.parse(A.offlineList()); } catch (e) { data = {items: []}; }
      data.items = data.items || [];
      data.items = data.items.filter(dlVisible);  // only this profile's downloads (unless shared)
      if (window.laternaOfflineAllowed) data.items = data.items.filter(e => laternaOfflineAllowed(e.id));  // offline: age limit of the chosen profile
      const key = JSON.stringify(data) + view + selecting + [...sel].join(",");
      if (!force && key === last) return;
      last = key;
      root.querySelector("#dlhead").innerHTML = head();
      root.querySelector("#dlselinfo").textContent = `${sel.size} ausgewählt`;
      root.querySelector("#dlselbar").hidden = !selecting;
      root.querySelector("#dlselq").hidden = !canSwitch();
      main.innerHTML = view ? showPage(view) : overview();
    };
    const delIds = async (ids, what) => {
      if (!ids.length) return;
      const bytes = data.items.filter(e => ids.includes(e.id)).reduce((n, e) => n + (e.size || 0), 0);
      if (!await uiConfirm(`${what} vom Gerät löschen?${bytes ? `\n${gb(bytes)} werden frei.` : ""}`)) return;
      const delOne = id => window.LATERNA_DL_SHARED || !A.offlineDeleteFor ? A.offlineDelete(String(id)) : A.offlineDeleteFor(String(id), LATERNA.user.id);
      ids.forEach(id => { delOne(id); sel.delete(id); });
      toast(ids.length === 1 ? "Gelöscht" : `${ids.length} Downloads gelöscht`);
      render(true);
    };
    const pickMany = ids => { const all = ids.every(i => sel.has(i)); ids.forEach(i => all ? sel.delete(i) : sel.add(i)); render(true); };
    const openView = v => {
      if (v && !view) history.pushState({dlshow: v}, "");   // Android back: from a show back to the overview
      else if (!v && view && history.state && history.state.dlshow) { history.back(); return; }
      view = v; window.scrollTo(0, 0); render(true);
    };
    window.addEventListener("popstate", () => { view = history.state && history.state.dlshow || null; render(true); });
    root.addEventListener("click", async e => {
      const b = e.target.closest("#dlorph"); if (!b) return;
      if (!await uiConfirm(`${b.dataset.n} alte Download${b.dataset.n === "1" ? "" : "s"} (${gb(+b.dataset.size)}) von diesem Gerät löschen?\n\nSie stammen aus einer früheren Laterna-Datenbank und sind keinem Titel oder Profil mehr zugeordnet.`)) return;
      const freed = A.removeOrphans();
      toast(`Alte Downloads entfernt – ${gb(freed)} frei`);
      b.remove();
    });
    root.addEventListener("change", e => { if (e.target.id === "dlwifi") A.setWifiOnly(e.target.checked); else if (e.target.id === "dlauto") { A.setAutoDelete(e.target.checked); toast(e.target.checked ? "Fertig geschaute Downloads werden ab jetzt vom Gerät gelöscht" : "Downloads bleiben auch nach dem Schauen auf dem Gerät"); } });
    root.addEventListener("click", async e => {
      const t = e.target.closest("button,[data-pick]");
      if (!t) return;
      const d = t.dataset;
      if (t.id === "dlsel") { selecting = !selecting; sel.clear(); render(true); }
      else if (t.id === "dlback") openView(null);
      else if (t.id === "dlselw") { data.items.filter(x => x.watched).forEach(x => sel.add(x.id)); render(true); }
      else if (t.id === "dlsela") pickMany(data.items.map(x => x.id));
      else if (t.id === "dlselq") { if (sel.size) switchDialog([...sel]); else toast("Erst Downloads auswählen"); }
      else if (t.id === "dlswshow") switchDialog((shows()[view] || []).map(x => x.id));
      else if (t.id === "dlseld") { delIds([...sel], sel.size === 1 ? "1 Download" : `${sel.size} Downloads`); if (!data.items.length) { selecting = false; render(true); } }
      else if (t.id === "dlallshow") { const ids = (shows()[view] || []).map(x => x.id); selecting ? pickMany(ids) : delIds(ids, `Alle ${ids.length} Folgen`); }
      else if (d.movie) {
        const id = +d.movie, m = data.items.find(x => x.id === id);
        if (selecting) { sel.has(id) ? sel.delete(id) : sel.add(id); render(true); }
        else if (!m) return;
        else if (m.state === "done") A.offlinePlay(String(id));
        else if (m.state === "error") { if (await uiConfirm(`${errTxt(m)}\n\nNochmal versuchen?`)) A.offlineRetry(String(id)); }
        else if (await uiConfirm("Download abbrechen und löschen?")) { window.LATERNA_DL_SHARED || !A.offlineDeleteFor ? A.offlineDelete(String(id)) : A.offlineDeleteFor(String(id), LATERNA.user.id); render(true); }
      }
      else if (d.show) { if (selecting) pickMany((shows()[d.show] || []).map(x => x.id)); else openView(d.show); }
      else if (d.pick) { const id = +d.pick; sel.has(id) ? sel.delete(id) : sel.add(id); render(true); }
      else if (d.play) A.offlinePlay(d.play);
      else if (d.retry) A.offlineRetry(d.retry);
      else if (d.del) delIds([+d.del], "Diese Folge");
    });
    render(true);
    const timer = setInterval(() => { if (!document.body.contains(root)) clearInterval(timer); else render(false); }, 2000);
  },
  async home(app) {
    const params = new URLSearchParams(location.search);
    const remembered = LATERNA.prefs.remember_tab !== false ? localStorage.getItem("laterna.hometab") : null;
    const tab = params.get("tab") || remembered || LATERNA.prefs.start_tab || "home";
    if (LATERNA.prefs.remember_tab !== false && !document.body.classList.contains("skinpreview")) localStorage.setItem("laterna.hometab", tab);
    const tabs = [["home", "Startseite"], ["trending", "Angesagt"], ["activity", "Aktivität"], ["profile", "Mein Profil"]];
    const bar = `<div class="hometabs"><span class="crumb">${esc(tabs.find(t => t[0] === tab)?.[1] || "Startseite")}</span><nav>${tabs.map(([k, l]) =>
      `<a href="/?tab=${k}" class="${k === tab ? "on" : ""}">${l}</a>`).join("")}</nav></div>`;
    if (tab === "trending") {
      const d = await api("/trending");
      app.innerHTML = bar + (section("Beliebt auf diesem Server (30 Tage)", d.popular) + section("Neu hinzugefügt", d.newest) + section("Am besten bewertet", d.top_rated)
        || "<div class='empty'><b>🔥</b>Noch keine Wiedergaben in den letzten 30 Tagen.</div>");
      return;
    }
    if (tab === "activity") {
      const d = await api("/activity");
      app.innerHTML = bar + (d.length ? `<div class="feed">${d.map(a => `<a class="feeditem" href="/item/${a.item.type === "episode" && a.item.show ? a.item.show.id : a.item.id}">
          ${avatarHtml(a.who)}<div class="feedtext"><b>${a.who.me ? "Du" : esc(a.who.name)}</b> ${a.who.me ? "hast" : "hat"} <b>${esc(a.item.show ? a.item.show.title + " – " : "")}${esc(a.item.title)}</b> gesehen
          <span class="muted">${fmtAgo(a.at)}</span></div><div class="feedposter">${artwork(a.item, a.item.type === "episode")}</div></a>`).join("")}</div>`
        : `<div class="empty"><b>👥</b>Noch keine Aktivität. Andere erscheinen hier, wenn sie ihren Abspielverlauf teilen (Einstellungen › Konto).</div>`);
      return;
    }
    if (tab === "profile") {
      const d = await api("/me/overview"), u = d.user, st = d.stats;
      app.innerHTML = bar + `<div class="profilehead">${avatarHtml({name: u.display_name, avatar_url: u.avatar_url}, "big")}
        <div><h1>${esc(u.display_name)}</h1><p class="muted">${esc(u.email || u.username)} · Mitglied seit ${fmtDay(u.created_at || 0)}</p>
        <div class="statrow">${[["Gesehen", st.watched || 0], ["Filme", st.movies || 0], ["Episoden", st.episodes || 0], ["Stunden", Math.round((st.seconds || 0) / 3600)],
          ["Wiedergaben (30 T.)", st.plays_30d], ["Merkliste", st.watchlist]].map(([l, v]) => `<div class="stat"><b>${v}</b><span>${l}</span></div>`).join("")}</div>
        <p><a href="/settings#konto"><button>Profil bearbeiten</button></a> <a href="/watchlist"><button>${ICON.bookmark} Merkliste</button></a></p></div></div>`
        + (section("Zuletzt gesehen", d.recent) || "<p class='muted'>Noch nichts gesehen.</p>");
      return;
    }
    const d = await api("/home");
    let html = heroBanner(d.hero)
      + tileRow("Sender", d.networks, "/sender", "Serie")
      + tileRow("Studios", d.studios, "/studio", "Titel")
      + tileRow("Genre", d.genres, "/genre", "Titel")
      + section("Weiterschauen", d.continue_watching, {play: true, wide: true})
      + section("Weiterhören", d.continue_listening)
      + section("Empfehlungen für dich", d.recommended)
      + section("Merkliste", d.watchlist, {more: "/watchlist"})
      + d.per_library.map(pl => section("Zuletzt in " + pl.library.name + " hinzugefügt", pl.items, {more: pl.library.id ? `/library/${pl.library.id}?sort=added` : null, wide: pl.library.type === "other"})).join("")
      + (d.genre_rows || []).map(gr => section(gr.genre, gr.items, {more: "/genre?name=" + encodeURIComponent(gr.genre)})).join("");
    if (!html) {
      html = `<div class="empty"><b>🎞</b><h2 style="justify-content:center">Noch keine Inhalte</h2><p>${LATERNA.user.is_admin ? 'Lege unter <a href="/settings#mediatheken" style="color:var(--accent)">Einstellungen</a> eine Mediathek an.' : "Der Administrator hat noch keine Mediathek eingerichtet."}</p></div>`;
    }
    app.innerHTML = bar + html;
    bindHero();
    bindNetworkRow(app);
    bindPhotos(app, d.per_library.filter(pl => pl.library.type === "photo").flatMap(pl => pl.items));
    if (!LATERNA.prefs.history_prompt_done) historyPrompt(d.hero);
  },

  async switch(app) { await switchUser(app); },

  async link(app) {
    const pre = (new URLSearchParams(location.search).get("code") || "").toUpperCase();
    app.innerHTML = `<div class="linkbox"><h1>Fernseher koppeln</h1>
      <p>Gib den Code ein, den die Laterna-App auf dem Fernseher zeigt. Der Fernseher wird dann mit <b>deinem Konto</b> angemeldet. Am Fernseher kannst du danach über „Wer schaut?“ auch andere Profile von Laterna Home wählen.</p>
      <input id="lcode" maxlength="7" value="${esc(pre)}" placeholder="ABC123" autocomplete="off" autocapitalize="characters" spellcheck="false">
      <p><button class="primary" id="lok">Koppeln</button></p><p id="lmsg"></p></div>`;
    const inp = $("#lcode"), msg = $("#lmsg");
    inp.focus();
    inp.oninput = () => { inp.value = inp.value.toUpperCase().replace(/[^A-Z0-9]/g, ""); if (inp.value.length === 6) $("#lok").click(); };
    $("#lok").onclick = async () => {
      msg.className = "hint"; msg.textContent = "Kopple…";
      try { const r = await api("/tv/pair/confirm", {method: "POST", body: {code: inp.value}}); msg.className = "ok"; msg.textContent = `✓ ${r.device} ist jetzt angemeldet. Du kannst diese Seite schließen.`; }
      catch (e) { msg.className = "bad"; msg.textContent = e.message; }
    };
    if (pre.length === 6) $("#lok").click();  // came here via the QR code on the TV: the code is already there
  },

  async person(app) {
    const d = await api(`/person/${LATERNA.pageId}`);
    document.title = d.name + " – Laterna";
    const age = (from, to) => { if (!from) return null; const a = new Date(from), b = to ? new Date(to) : new Date(); let y = b.getFullYear() - a.getFullYear(); if (b < new Date(b.getFullYear(), a.getMonth(), a.getDate())) y--; return y; };
    const day = s => s ? new Date(s).toLocaleDateString("de-AT", {day: "numeric", month: "long", year: "numeric"}) : null;
    const facts = [
      d.known_for ? ["Bekannt für", esc(d.known_for)] : null,
      d.birthday ? ["Geboren", `${day(d.birthday)}${d.deathday ? "" : ` (${age(d.birthday)} Jahre)`}${d.place_of_birth ? "<br><span class='muted'>" + esc(d.place_of_birth) + "</span>" : ""}`] : null,
      d.deathday ? ["Gestorben", `${day(d.deathday)} (${age(d.birthday, d.deathday)} Jahre)`] : null,
    ].filter(Boolean);
    const bio = d.biography || "";
    app.innerHTML = `<div class="persontop">
        <div class="personphoto">${d.photo ? `<img src="${d.photo}" alt="">` : `<span>${esc(initials(d.name))}</span>`}</div>
        <div class="personmeta"><h1>${esc(d.name)}</h1>
          <div class="personfacts">${facts.map(([k, v]) => `<div><span class="muted">${k}</span><div>${v}</div></div>`).join("")}</div>
          ${bio ? `<div class="doverview" id="pbio">${esc(bio).replace(/\n\n/g, "<br><br>")}</div>${bio.length > 420 ? `<a href="#" class="moreov" id="pmore">Mehr ⌄</a>` : ""}${d.biography_lang === "en" ? `<p class="hint">Biografie nur auf Englisch verfügbar.</p>` : ""}` : `<p class="muted">Keine Biografie bei TMDB.</p>`}
          <p class="hint"><a href="${d.tmdb_link}" target="_blank" style="color:var(--accent)">Bei TMDB ansehen</a>${d.imdb ? ` · <a href="https://www.imdb.com/name/${esc(d.imdb)}/" target="_blank" style="color:var(--accent)">IMDb</a>` : ""}</p>
        </div></div>
      ${d.in_library.length ? section("In deiner Mediathek", d.in_library) : ""}
      ${d.known.length ? `<h2>Bekannt aus</h2><div class="hscroll">${d.known.map(k => `<a class="card ext" href="${k.link}" target="_blank" title="${esc(k.title)} bei TMDB">
          <div class="poster">${k.poster ? `<img src="${k.poster}" alt="" loading="lazy">` : `<div class="ph"><span><b>🎞</b>${esc(k.title)}</span></div>`}</div>
          <div class="ctitle">${esc(k.title)}</div><div class="csub">${esc([k.year, k.role].filter(Boolean).join(" · "))}</div></a>`).join("")}</div>
          <p class="hint">Titel, die nicht in deiner Mediathek sind, öffnen TMDB.</p>` : ""}`;
    const pm = $("#pmore"); if (pm) pm.onclick = e => { e.preventDefault(); $("#pbio").classList.toggle("open"); pm.textContent = $("#pbio").classList.contains("open") ? "Weniger ⌃" : "Mehr ⌄"; };
  },

  async watchlist(app) {
    const items = await api("/watchlist");
    app.innerHTML = `<div class="toolbar"><h1>Merkliste</h1><span class="muted">${items.length} Einträge</span></div>`
      + (items.length ? `<div class="grid">${items.map(i => card(i)).join("")}</div>`
        : `<div class="empty"><b>🔖</b>Noch nichts gemerkt. Auf der Detailseite eines Films oder einer Serie „Zur Merkliste“ wählen.</div>`);
  },

  async genre(app) {
    const name = new URLSearchParams(location.search).get("name") || "";
    const items = await api("/genre?name=" + encodeURIComponent(name));
    document.title = name + " – " + document.title;
    app.innerHTML = `<div class="toolbar"><h1>${esc(name)}</h1><span class="muted">${items.length} Titel</span></div>`
      + (items.length ? `<div class="grid">${items.map(i => card(i)).join("")}</div>`
        : `<div class="empty"><b>🎞</b>Keine Filme oder Serien in diesem Genre.</div>`);
  },

  async sender(app) { await labelPage(app, "sender", "Keine Serien oder Filme von diesem Sender."); },
  async studio(app) { await labelPage(app, "studio", "Keine Filme oder Serien von diesem Studio."); },

  async wizard(app) { await serverWizard(app); },
  async websetup(app) { await webSetup(app); },

  async library(app) {
    const libs = await api("/libraries");
    const lib = libs.find(l => l.id === LATERNA.pageId);
    if (!lib) { app.innerHTML = "<p class='error'>Mediathek nicht gefunden</p>"; return; }
    if (lib.type === "music") musicCtx = true;
    const folderBased = lib.type === "photo" || lib.type === "other";
    const mixed = lib.type === "mixed";
    const conf = {
      movie: {type: "movie", unit: "Filme", sorts: [["title", "Titel"], ["added", "Zuletzt hinzugefügt"], ["year", "Jahr"], ["rating", "Bewertung"]]},
      tv: {type: "show", unit: "Serien", sorts: [["title", "Titel"], ["added", "Zuletzt hinzugefügt"], ["year", "Jahr"], ["rating", "Bewertung"]]},
      music: {type: "artist", unit: "Künstler", sorts: [["title", "Name"], ["added", "Zuletzt hinzugefügt"]]},
      photo: {type: null, unit: "Einträge", sorts: [["folder", "Name"], ["added", "Zuletzt hinzugefügt"], ["date", "Datum"]]},
      other: {type: null, unit: "Einträge", sorts: [["folder", "Name"], ["added", "Zuletzt hinzugefügt"]]},
      mixed: {type: null, unit: "Serien & Filme", sorts: [["title", "Titel"], ["added", "Zuletzt hinzugefügt"], ["year", "Jahr"], ["rating", "Bewertung"]]},
    }[lib.type];
    const params = new URLSearchParams(location.search);
    const sort = params.get("sort") || conf.sorts[0][0];
    const view = lib.type === "music" ? (params.get("view") || "artists") : null;
    let q = `/items?library_id=${lib.id}&sort=${sort}&limit=5000`;
    if (mixed) q += "&parent_id=0";  // top-level items of the library = shows + movies
    else if (folderBased) q += sort === "added" || sort === "date" ? `&type=${lib.type === "photo" ? "photo" : "video"}` : "&parent_id=0";
    else q += `&type=${view === "albums" ? "album" : conf.type}`;
    const items = await api(q);
    app.innerHTML = `<div class="toolbar"><h1>${esc(lib.name)}</h1><span class="muted">${items.length} ${view === "albums" ? "Alben" : conf.unit}</span>
      ${lib.type === "music" ? `<div class="seg"><a href="?view=artists" class="${view === "artists" ? "on" : ""}">Künstler</a><a href="?view=albums" class="${view === "albums" ? "on" : ""}">Alben</a></div>` : ""}
      <span style="flex:1"></span>
      <select id="sort">${conf.sorts.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
      ${LATERNA.user.is_admin ? `<button id="editlib" title="Mediathek bearbeiten">${ICON.pencil}</button><button id="rescan"${lib.blocked_by ? ` disabled title="Die Freigabe „${esc(lib.blocked_by)}“ ist nicht verbunden"` : ""}>Scannen</button>` : ""}</div>
      ${LATERNA.user.is_admin && lib.blocked_by ? shareNote([lib.blocked_by]) : ""}
      ${items.length ? `<div class="grid ${lib.type === "other" ? "widegrid" : ""}">${items.map(i => card(i)).join("")}</div>` : `<div class="empty"><b>${libIcon(lib.type)}</b>Noch nichts gefunden${lib.reachable ? "" : " – Ordner nicht erreichbar"}.</div>`}`;
    $("#sort").value = sort;
    $("#sort").onchange = e => { params.set("sort", e.target.value); if (musicCtx) musicGo(location.pathname + "?" + params); else location.search = params; };
    const rs = $("#rescan");
    if (rs) rs.onclick = async () => { await api(`/libraries/${lib.id}/scan`, {method: "POST"}); rs.textContent = "Scan läuft…"; rs.disabled = true; };
    const ed = $("#editlib");
    if (ed) ed.onclick = () => libraryDialog(lib);
    bindPhotos(app, items);
  },

  async item(app) {
    const it = await api(`/items/${LATERNA.pageId}`);
    if (it.type === "album" || it.type === "artist") return musicPage(app, it);
    if (it.type === "folder") return folderPage(app, it);
    if (it.type === "photo") { app.innerHTML = ""; return lightbox([it], 0, () => history.back()); }
    if (it.type === "track") { location.replace(`/item/${it.parent_id}`); return; }
    // there is no separate season page: show the series page with this season preselected (breadcrumb, new tab, old links)
    if (it.type === "season" && it.parent) {
      history.replaceState({...(history.state || {}), season: it.id}, "", `/item/${it.parent.id}`);
      LATERNA.pageId = it.parent.id;
      return detailPage(app, await api(`/items/${it.parent.id}`));
    }
    return detailPage(app, it);
  },

  async search(app) {
    // live: results and suggestions (titles, people) appear while typing, the field keeps the focus
    const q0 = new URLSearchParams(location.search).get("q") || "";
    app.innerHTML = `<form class="msearch" action="/search" method="get"><input name="q" type="search" placeholder="Titel, Genre oder Schauspieler suchen…" value="${esc(q0)}" autocomplete="off"><button type="submit" aria-label="Suchen">⌕</button></form>
      <div class="tsug" id="tsug"></div><div id="sres"></div><div id="sdisc"></div>`;
    const inp = $(".msearch input", app), sug = $("#tsug", app), res = $("#sres", app);
    let timer = null, seq = 0;
    const run = async q => {
      const my = ++seq; q = q.trim();
      history.replaceState(null, "", q ? `/search?q=${encodeURIComponent(q)}` : "/search");
      if (q.length < 2) { sug.innerHTML = ""; res.innerHTML = `<div class="toolbar"><h1>Suche</h1></div><p class="muted">Titel, Genre oder Schauspieler eingeben – die Treffer erscheinen beim Tippen.</p>`; return; }
      const [items, ta] = await Promise.all([api(`/search?q=${encodeURIComponent(q)}`), api(`/search/typeahead?q=${encodeURIComponent(q)}`).catch(() => ({titles: [], people: []}))]);
      if (my !== seq) return;
      sug.innerHTML = [...ta.titles.map(t => `<a class="sgch" href="/item/${t.id}">${t.type === "show" ? "📺" : "🎬"} ${esc(t.title)}${t.year ? ` <span class="muted">${t.year}</span>` : ""}</a>`),
        ...ta.people.map(p => p.id ? `<a class="sgch person" href="/person/${p.id}">👤 ${esc(p.name)}</a>` : `<a class="sgch person" href="/search?q=${encodeURIComponent(p.name)}">👤 ${esc(p.name)}</a>`)].join("");
      const groups = [["movie", "Filme"], ["show", "Serien"], ["episode", "Episoden"], ["artist", "Künstler"], ["album", "Alben"], ["track", "Titel"], ["video", "Videos"]].map(([t, label]) => section(label, items.filter(i => i.type === t), {play: t === "episode"})).join("");
      res.innerHTML = `<div class="toolbar"><h1>Suche: ${esc(q)}</h1><span class="muted">${items.length} Treffer</span></div>` + (groups || "<div class='empty'><b>⌕</b>Keine Treffer in Laterna.</div>");
      if (LATERNA.user && LATERNA.user.can_discover !== false) discoverInto($("#sdisc", app), q, () => my === seq);  // switched off per user in Zugriff
    };
    inp.oninput = () => { clearTimeout(timer); timer = setTimeout(() => run(inp.value), 300); };
    addClearButton(inp, () => { clearTimeout(timer); run(""); });
    $(".msearch", app).onsubmit = e => { e.preventDefault(); clearTimeout(timer); run(inp.value); };
    run(q0);
    if (!q0 || matchMedia("(max-width:700px)").matches) inp.focus();
  },

  async settings(app) {
    if (!window.SettingsPage) await new Promise(r => window.addEventListener("load", r, {once: true}));
    return window.SettingsPage(app);
  },
};

// Suche & Anfragen: Titel, die (noch) nicht in Laterna sind – TMDB/Lidarr, Status in Radarr/Sonarr/Lidarr und Seerr,
// anfordern über Seerr oder direkt, Links zum Öffnen dort
let discoverKind = "all";
async function discoverInto(box, q, current) {
  if (!box) return;
  box.innerHTML = `<h2 class="dsch">Nicht in Laterna – anfordern</h2><p class="muted">Suche bei TMDB${"…"}</p>`;
  let d;
  try { d = await api(`/discover?q=${encodeURIComponent(q)}&kind=${discoverKind}`); }
  catch (e) { if (current()) box.innerHTML = `<h2 class="dsch">Nicht in Laterna – anfordern</h2><p class="muted">${esc(e.message)}</p>`; return; }
  if (!current()) return;
  const tabs = [["all", "Alle"], ["movie", "Filme"], ["tv", "Serien"], ...(d.arr.music ? [["music", "Musik"]] : [])];
  const kindName = {movie: "Film", tv: "Serie", music: "Künstler"};
  const canRequest = it => !it.laterna_id && !(it.arr && it.arr.monitored) && !it.seerr && (d.can_add || d.mode !== "off") && (d.arr[it.kind] || (d.seerr && it.kind !== "music"));
  const card = (it, i) => {
    const chips = [it.laterna_id ? `<a class="dchip ok" href="/item/${it.laterna_id}">In Laterna ›</a>` : "",
      it.arr ? `<span class="dchip ${it.arr.have ? "ok" : ""}">${esc(it.arr.service)}: ${it.arr.have ? "Datei da" : it.arr.monitored ? "überwacht, wird gesucht" : "nicht überwacht"}</span>` : "",
      it.seerr ? `<span class="dchip">Seerr: ${esc(it.seerr)}</span>` : "",
      it.langs ? `<span class="dchip dlangs" title="Tonspuren der vorhandenen Datei">${langsLine(it.langs)}</span>` : ""].join("");
    return `<div class="dcard"><div class="dposter">${it.poster ? `<img src="${esc(it.poster)}" alt="" loading="lazy">` : `<div class="ph">${it.kind === "music" ? "♫" : "🎬"}</div>`}</div>
      <div class="dinfo"><div class="dt"><b>${esc(it.title)}</b>${it.year ? ` <span class="muted">${it.year}</span>` : ""} <span class="dkind">${kindName[it.kind]}</span></div>
      ${it.subtitle ? `<div class="muted">${esc(it.subtitle)}</div>` : ""}<div class="dov">${esc(it.overview || "")}</div>
      <div class="dchips">${chips}</div>
      <div class="dact">${canRequest(it) ? `<button class="primary" data-dreq="${i}">${ICON.download || ""} Anfordern</button>` : ""}${it.links.map(l => `<a class="btnlike" href="${esc(l.url)}" target="_blank" rel="noopener">In ${esc(l.label)} öffnen ↗</a>`).join("")}</div></div></div>`;
  };
  box.innerHTML = `<h2 class="dsch">Nicht in Laterna – anfordern</h2><div class="segtabs dtabs">${tabs.map(([k, l]) => `<button class="${discoverKind === k ? "primary" : ""}" data-dkind="${k}">${l}</button>`).join("")}</div>
    ${d.error ? `<p class="bad">${esc(d.error)}</p>` : ""}${d.items.length ? `<div class="dgrid">${d.items.map(card).join("")}</div>` : d.error ? "" : `<p class="muted">Nichts gefunden.</p>`}
    ${!d.seerr && !d.arr.movie && !d.arr.tv ? `<p class="hint">Zum Anfordern ${LATERNA.user.is_admin ? `unter <a href="/settings#agenten" style="color:var(--accent)">Metadaten &amp; Dienste</a> Seerr, Radarr oder Sonarr eintragen` : "muss der Admin Seerr, Radarr oder Sonarr eintragen"}.</p>` : ""}`;
  box.querySelectorAll("[data-dkind]").forEach(b => b.onclick = () => { discoverKind = b.dataset.dkind; discoverInto(box, q, current); });
  box.querySelectorAll("[data-dreq]").forEach(b => b.onclick = () => requestDialog(d.items[+b.dataset.dreq], d, () => discoverInto(box, q, current)));
}

async function requestDialog(it, d, done) {
  // only the Hauptadmin loads right away; everyone else asks, and the Hauptadmin approves (also the way via Seerr)
  const admin = !!d.can_add, svcName = {movie: "Radarr", tv: "Sonarr", music: "Lidarr"}[it.kind];
  const ways = [...(d.seerr && it.kind !== "music" ? [["seerr", "Über Seerr", admin ? "Seerr kümmert sich um Freigabe und Benachrichtigung" : "der Admin gibt die Anfrage frei, dann geht sie an Seerr"]] : []),
    ...(d.arr[it.kind] ? [["arr", admin ? `Direkt in ${svcName}` : `Über ${svcName}`, admin ? "wird gleich angelegt und gesucht" : "der Admin gibt die Anfrage frei"]] : [])];
  const m = modal(`<h2>Anfordern: ${esc(it.title)}${it.year ? ` (${it.year})` : ""}</h2>
    ${ways.length > 1 ? ways.map(([k, l, h], i) => `<label class="rqway"><input type="radio" name="rqway" value="${k}" ${i === 0 ? "checked" : ""}><span><b>${l}</b><span class="muted">${h}</span></span></label>`).join("") : `<p class="muted">${ways[0][1]} – ${ways[0][2]}</p>`}
    <div id="rqopts"></div><p class="hint rqmsg"></p>
    <div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="rqgo">${admin ? "Anfordern" : "Anfrage senden"}</button><button id="rqx">Abbrechen</button></div>`);
  const way = () => (m.querySelector("[name=rqway]:checked") || {value: ways[0][0]}).value;
  const optsBox = $("#rqopts", m);
  let inst = [];
  const drawOpts = async () => {
    optsBox.innerHTML = "";
    if (!admin || way() !== "arr") return;
    optsBox.innerHTML = `<p class="muted">Lade Einstellungen aus ${svcName} …</p>`;
    try { const o = await api(`/discover/options?kind=${it.kind}`); inst = o.instances; const df = o.defaults || {};
      const sel = (id, label, list) => `<label>${label}</label><select id="${id}">${list}</select>`;
      const cur = inst.find(x => x.id === df.service) || inst[0];
      const fill = c => `${sel("rqprof", "Qualitätsprofil", (c.profiles || []).map(p => `<option value="${p.id}" ${String(p.id) === String(df.profile) ? "selected" : ""}>${esc(p.name)}</option>`).join(""))}
        ${sel("rqroot", "Ordner", (c.roots || []).map(r => `<option ${r === df.root ? "selected" : ""}>${esc(r)}</option>`).join(""))}
        ${c.metadata && c.metadata.length ? sel("rqmeta", "Metadatenprofil", c.metadata.map(p => `<option value="${p.id}" ${String(p.id) === String(df.metadata) ? "selected" : ""}>${esc(p.name)}</option>`).join("")) : ""}`;
      optsBox.innerHTML = (inst.length > 1 ? sel("rqsvc", "Instanz", inst.map(x => `<option value="${esc(x.id)}" ${x === cur ? "selected" : ""}>${esc(x.name)}</option>`).join("")) : "") + `<div id="rqfill">${cur.error ? `<p class="bad">${esc(cur.error)}</p>` : fill(cur)}</div>`;
      const s = $("#rqsvc", m); if (s) s.onchange = () => { const c = inst.find(x => x.id === s.value); $("#rqfill", m).innerHTML = c.error ? `<p class="bad">${esc(c.error)}</p>` : fill(c); };
    } catch (e) { optsBox.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
  };
  m.querySelectorAll("[name=rqway]").forEach(r => r.onchange = drawOpts);
  drawOpts();
  $("#rqx", m).onclick = () => m.remove();
  $("#rqgo", m).onclick = async () => {
    const b = $("#rqgo", m); b.disabled = true;
    const v = id => { const e = $("#" + id, m); return e ? e.value : null; };
    try {
      const r = await api("/discover/request", {method: "POST", body: {kind: it.kind, key: String(it.tmdb_id || it.mbid), title: it.title, year: it.year, poster: it.poster, via: way(),
        opts: admin ? {service: v("rqsvc") || (inst[0] || {}).id, profile: v("rqprof"), root: v("rqroot"), metadata: v("rqmeta")} : null}});
      m.remove(); toast(r.message); if (done) done();
    } catch (e) { $(".rqmsg", m).textContent = e.message; $(".rqmsg", m).className = "hint rqmsg bad"; b.disabled = false; }
  };
}

function sessionsTable(sessions) {
  if (!sessions || !sessions.length) return "<p class='hint'>Keine aktiven Wiedergaben.</p>";
  return `<table><tr><th>Benutzer</th><th>Titel</th><th>Methode</th><th>Qualität</th><th>Position</th><th>Übertragen</th><th></th></tr>` +
    sessions.map(s => `<tr><td>${esc(s.user)}</td><td><a href="/item/${s.item_id}">${esc(s.title)}</a></td><td>${esc(s.method)}${s.method === "transcode" ? " (" + esc(s.hw) + ")" : ""}</td><td>${esc(s.quality)}</td><td>${fmtDur(s.position)}</td><td>${fmtBytes(s.bytes_sent)}</td><td><button data-stop="${s.id}">Stop</button></td></tr>`).join("") + "</table>";
}

async function accountSettings(inner = false) {
  const me = await api("/auth/me");
  const linked = Object.fromEntries(me.identities.map(i => [i.provider, i]));
  const provs = [["google", "Google"], ["apple", "Apple"]].filter(([k]) => me.providers[k] || linked[k]);
  const html = `<p>Angemeldet als <b>${esc(me.username)}</b>${me.email && me.email !== me.username ? ` · ${esc(me.email)}` : ""}</p>
    <div class="row"><input id="mypw" type="password" placeholder="${me.has_password ? "Neues Passwort" : "Passwort festlegen (optional)"}" autocomplete="new-password"><button id="savepw">${me.has_password ? "Passwort ändern" : "Passwort festlegen"}</button></div>
    <p class="hint">Passwort-Anforderungen: ${me.password_rules.map(esc).join(", ")}.</p>
    ${provs.length ? `<h3>Verknüpfte Konten</h3><div class="row">${provs.map(([k, label]) => linked[k]
      ? `<span>${label}: <b>${esc(linked[k].email || "verknüpft")}</b></span><button data-unlink="${k}">Trennen</button>`
      : `<a href="/auth/${k}/start?link=1&next=/settings"><button>Mit ${label} verknüpfen</button></a>`).join("")}</div>` : ""}
    <h3>Abspielverlauf</h3>
    <div class="row"><select id="histvis" style="min-width:260px"><option value="private">Privat</option><option value="users">Für alle Benutzer dieses Servers sichtbar</option></select><span class="hint">Andere sehen dann auf der Detailseite, dass du einen Titel gesehen hast.</span></div>
    <h3>Seitenleiste</h3><p><a href="/setup/web"><button>Seitenleiste anpassen</button></a></p>
    <p class="hint">API-Key für Integrationen (Header <code>X-Api-Key</code>): <code>${esc(me.api_key)}</code> · <a href="/api/docs" target="_blank">API-Dokumentation</a></p>`;
  if (inner) return html;
  setTimeout(bindAccount, 0);
  return `<div class="settings"><h1>Konto</h1><section>${html}</section></div>`;
}
function bindAccount() {
  const hv = $("#histvis");
  if (hv) { hv.value = LATERNA.prefs.history_visibility || "private"; hv.onchange = async () => { await api("/me/prefs", {method: "PUT", body: {history_visibility: hv.value, history_prompt_done: true}}); }; }
  document.querySelectorAll("[data-unlink]").forEach(b => b.onclick = async () => { if (!await uiConfirm("Verknüpfung trennen?")) return; try { await api(`/auth/identities/${b.dataset.unlink}`, {method: "DELETE"}); location.reload(); } catch (e) { await uiAlert(e.message); } });
  const b = $("#savepw");
  if (b) b.onclick = async () => { try { await api("/auth/password", {method: "POST", body: {password: $("#mypw").value}}); await uiAlert("Passwort geändert"); } catch (e) { await uiAlert(e.message); } };
}

// Classic Doctor Who: the BBC wiped the original - the episode is an official animation or a reconstruction (app/replacements.py)
const REPLACEMENT = {
  animation: ["Animation", "Das Original dieser Folge hat die BBC gelöscht. Zu sehen ist die offizielle Animation mit dem erhaltenen Originalton."],
  reconstruction: ["Rekonstruktion", "Das Original dieser Folge hat die BBC gelöscht. Zu sehen ist eine Rekonstruktion aus Standbildern mit dem erhaltenen Originalton."]};
function replacementBadge(e) {
  const r = REPLACEMENT[e && e.replacement];
  return r ? `<span class="repl ${e.replacement}" title="${r[1]}">${r[0]}</span>` : "";
}
function replacementNote(e) {
  const r = REPLACEMENT[e && e.replacement];
  return r ? `<p class="repnote">${r[1]}</p>` : "";
}


// round tick on the right of every episode: mark it as watched / not watched without leaving the list (user wish 2026-11-20)
function epWatchBtn(id, on) {
  return `<span class="epwatch${on ? " on" : ""}" role="button" tabindex="0" data-w="${id}" title="${on ? "Gesehen – klicken: als ungesehen markieren" : "Als gesehen markieren"}" aria-pressed="${on}"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M7.5 12.5l3 3 6-6.5"/></svg></span>`;
}
async function toggleEpWatched(b) {
  if (b.classList.contains("busy")) return;
  const on = !b.classList.contains("on"), card = b.closest(".ep");
  b.classList.add("busy");
  try { await api(`/items/${b.dataset.w}/watched?value=${on}`, {method: "POST"}); } catch (err) { b.classList.remove("busy"); return toast(err.message || "Fehler"); }
  b.classList.remove("busy");
  watchedChanged();
  applyEpWatched(b, on);
}
function applyEpWatched(b, on) {
  const card = b.closest(".ep");
  b.outerHTML = epWatchBtn(b.dataset.w, on);
  if (!card) return;
  const th = card.querySelector(".thumb");
  th.querySelectorAll(".watched,.bar").forEach(x => x.remove());  // gesehen: Haken; ungesehen: auch kein Fortschritt mehr
  if (on) th.insertAdjacentHTML("beforeend", "<div class='watched'>✓</div>");
  card.setAttribute("href", card.getAttribute("href").replace(/\?t=\d+$/, ""));
  // the season card above the list (✓ / eye in the middle) follows at once, not only after a reload
  const list = card.closest(".seasoneps .eplist"), sc = document.querySelector(".seasonpick .card.selseason .poster");
  if (list && sc) {
    const n = list.querySelectorAll(".epwatch").length, seen = list.querySelectorAll(".epwatch.on").length;
    sc.querySelectorAll(".seenc").forEach(x => x.remove());
    sc.insertAdjacentHTML("beforeend", seenBadge({type: "season", episode_count: n, unwatched_count: n - seen}));
  }
  syncSeasonBtn();
}
// "Staffel X als gesehen markieren" above the episode list of the chosen season (show page, like the TV app):
// the label follows the ticks of the episodes, so marking single episodes switches it too
function syncSeasonBtn() {
  const b = document.querySelector("#seasonw"), list = document.querySelector(".seasoneps .eplist");
  if (!b || !list) return;
  const ticks = list.querySelectorAll(".epwatch"), all = ticks.length > 0 && list.querySelectorAll(".epwatch.on").length === ticks.length;
  b.dataset.v = all ? "0" : "1";
  b.textContent = all ? `${b.dataset.name} als ungesehen markieren` : `✓ ${b.dataset.name} als gesehen markieren`;
}
// the ✓ button at the top of a show page after a whole season changed
async function refreshShowSeen(id) {
  const b = document.querySelector("#watched");
  if (!b) return;
  try {
    const it = (await api(`/seen-state?ids=${id}`))[id];
    if (!it) return;
    const on = !!(it.episode_count && !it.unwatched_count);
    b.classList.toggle("on", on);
    b.title = on ? "Als ungesehen markieren" : "Als gesehen markieren";
  } catch (e) {}
}

function episodeList(eps) {
  return `<div class="eplist">${eps.map(e => {
    const p = e.progress; const pct = p && !p.watched && e.duration ? Math.min(100, p.position / e.duration * 100) : 0;
    return `<a class="ep" href="/play/${e.id}${p && !p.watched && p.position > 30 ? "?t=" + Math.floor(p.position) : ""}">
      <div class="thumb">${artwork(e, true)}${LATERNA.user && LATERNA.user.is_admin ? `<span class="epbadimg" role="button" tabindex="0" data-id="${e.id}" title="Bild dieser Folge ändern oder sperren">🖼 Bild</span>` : ""}${flagsHtml(e.audio_langs)}${p && p.watched ? "<div class='watched'>✓</div>" : ""}${pct ? `<div class="bar"><i style="width:${pct}%"></i></div>` : ""}</div>
      <div class="body"><div><span class="num">${epNum(e)}</span>${esc(e.title)}${replacementBadge(e)} <span class="muted">${fmtDur(e.duration)}</span></div><p>${esc(e.overview || "")}</p></div>
      ${LATERNA.user ? epWatchBtn(e.id, !!(p && p.watched)) : ""}</a>`;
  }).join("")}</div>`;
}

async function identifyDialog(item) {
  const m = document.createElement("div"); m.className = "modal";
  m.innerHTML = `<div class="box"><h2>Identifizieren: ${esc(item.title)}</h2><div class="row"><input id="idq" value="${esc(item.title)}" style="flex:1"><button id="idsearch">Suchen</button><button id="idclose">Schließen</button></div><div id="idres" class="muted">Suche…</div></div>`;
  document.body.appendChild(m);
  const run = async () => {
    $("#idres", m).textContent = "Suche…";
    try {
      const res = await api(`/items/${item.id}/identify?query=${encodeURIComponent($("#idq", m).value)}`);
      $("#idres", m).innerHTML = res.length ? res.map(r => `<div class="cand" data-id="${r.tmdb_id}">${r.poster ? `<img src="${r.poster}">` : "<div style='width:60px'></div>"}<div><b>${esc(r.title)}</b> (${esc(r.year)})<br><span class="muted">${esc(r.overview)}</span></div></div>`).join("") : "Keine Treffer (TMDB-Key gesetzt?)";
      m.querySelectorAll(".cand").forEach(c => c.onclick = async () => { c.style.opacity = .5; await api(`/items/${item.id}/identify`, {method: "POST", body: {tmdb_id: +c.dataset.id}}); location.reload(); });
    } catch (e) { $("#idres", m).textContent = e.message; }
  };
  $("#idsearch", m).onclick = run; $("#idclose", m).onclick = () => m.remove(); run();
}

// SMB dialects for a share (app/shares.py SMB_VERSIONS); "" = newest, with automatic step down if the NAS can't
const SMB_VERSIONS = [["", "SMB 3.1.1 – neueste (Standard; kann der NAS sie nicht, nimmt Laterna automatisch 3.0, 2.1 oder 2.0)"],
  ["3.0", "SMB 3.0"], ["2.1", "SMB 2.1"], ["2.0", "SMB 2.0"], ["1.0", "SMB 1.0 – nur für sehr alte Geräte (unsicher)"]];

async function shareDialog(s, onSaved) {
  const m = document.createElement("div"); m.className = "modal picker-modal";
  const f = (id, label, val, type = "text", ph = "") => `<label>${label}</label><input id="${id}" type="${type}" value="${esc(val ?? "")}" placeholder="${esc(ph)}" style="width:100%">`;
  m.innerHTML = `<div class="box settings"><h2>Freigabe bearbeiten: ${esc(s.name)}</h2>
    ${f("e_name", "Name", s.name)}
    <label>Einbindeordner</label><div class="row" style="gap:.4em;flex-wrap:nowrap"><code style="flex:none">${esc(s.mount_point.slice(0, -s.slug.length))}</code><input id="e_mp" value="${esc(s.slug)}" style="flex:1;min-width:0"><button id="e_mpname" type="button" title="Aus dem Namen bilden">↻ aus Name</button></div>
    <p class="hint" style="margin-top:.3em">So heißt der Ordner, unter dem die Freigabe im Laterna-Container liegt. Änderst du ihn, ziehen die Pfade aller Mediatheken und Titel darauf mit – Gesehen-Status und Bewertungen bleiben.</p>
    <label>Typ</label><select id="e_type" style="width:100%"><option value="smb" ${s.type === "smb" ? "selected" : ""}>SMB / CIFS</option><option value="nfs" ${s.type === "nfs" ? "selected" : ""}>NFS</option></select>
    ${f("e_host", "Host oder IP", s.host)}${f("e_share", "Freigabe / Exportpfad", s.share)}${f("e_user", "Benutzer (SMB)", s.username)}
    ${f("e_pw", "Passwort (SMB)", "", "password", s.has_password ? "unverändert lassen = leer" : "")}${f("e_domain", "Domäne/Workgroup (optional)", s.domain)}
    <div id="e_smbv"><label>SMB-Version${s.smb_active ? ` <span class="muted">– verbunden mit SMB ${esc(s.smb_active)}</span>` : ""}</label>${SMB_VERSIONS.map(([v, label]) =>
      `<label style="color:inherit;display:block;margin:.25em 0"><input type="radio" name="e_vers" value="${v}" ${(s.smb_version || "") === v ? "checked" : ""} style="min-width:0;width:auto"> ${label}</label>`).join("")}</div>
    ${f("e_opts", "Zusätzliche Mount-Optionen", (s.options || "").split(",").map(o => o.trim()).filter(o => o && !o.startsWith("vers=")).join(","))}
    <label style="color:inherit"><input type="checkbox" id="e_ro" ${s.read_only ? "checked" : ""} style="min-width:0;width:auto"> nur lesen</label>
    <div class="row" style="margin-top:1em"><button class="primary" id="e_save">Speichern &amp; neu einbinden</button><button id="e_close">Abbrechen</button></div></div>`;
  document.body.appendChild(m);
  const smbOnly = () => { $("#e_smbv", m).style.display = $("#e_type", m).value === "smb" ? "" : "none"; };
  $("#e_type", m).onchange = smbOnly; smbOnly();
  $("#e_close", m).onclick = () => m.remove();
  // same rule as app/shares.py slugify()
  $("#e_mpname", m).onclick = () => { $("#e_mp", m).value = $("#e_name", m).value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "share"; };
  $("#e_save", m).onclick = async () => {
    const mp = $("#e_mp", m).value.trim();
    if (mp && mp !== s.slug && !await uiConfirm(`Einbindeordner von „${s.slug}“ auf „${mp}“ ändern?\n\nLaterna hält einen laufenden Suchlauf an, trennt die Freigabe kurz, bindet sie unter ${s.mount_point.slice(0, -s.slug.length)}${mp} ein und schreibt die Pfade der Mediatheken und Titel darauf um.`)) return;
    // SMB version as "vers=…" in the mount options; the newest (automatic) writes nothing
    const vers = $("#e_type", m).value === "smb" ? (m.querySelector("input[name=e_vers]:checked") || {}).value : "";
    const options = [...$("#e_opts", m).value.split(",").map(o => o.trim()).filter(o => o && !o.startsWith("vers=")), ...(vers ? [`vers=${vers}`] : [])].join(",");
    const body = {name: $("#e_name", m).value, type: $("#e_type", m).value, host: $("#e_host", m).value, share: $("#e_share", m).value,
      username: $("#e_user", m).value || null, password: $("#e_pw", m).value || null, domain: $("#e_domain", m).value || null, options: options || null, read_only: $("#e_ro", m).checked, mount_name: mp || null};
    // progress window: the steps the server reports (stop scan, unmount, mount, rewrite paths) while it works
    const box = $(".box", m);
    box.innerHTML = `<h2>Freigabe speichern: ${esc(body.name)}</h2><div id="e_prog"><p class="muted"><span class="spin"></span> Wird gestartet…</p></div><div class="row" style="margin-top:1em" id="e_done" hidden><button class="primary" id="e_ok">Schließen</button></div>`;
    const prog = $("#e_prog", box);
    const show = (p, final) => {
      if (!p.steps.length) return;
      prog.innerHTML = `<ol class="opsteps">${p.steps.map((t, i) => `<li class="${i < p.step || final && !p.error ? "ok" : i === p.step ? (p.error ? "bad" : "now") : "todo"}">${i < p.step || final && !p.error ? "✓" : i === p.step ? (p.error ? "✕" : `<span class="spin"></span>`) : "○"} ${esc(t)}</li>`).join("")}</ol>
        ${p.detail ? `<p class="hint">${esc(p.detail)}</p>` : ""}`;
    };
    let finished = false;
    const poll = async () => { if (finished) return; try { show(await api(`/shares/${s.id}/progress`)); } catch (e) { /* the result says it */ } if (!finished) setTimeout(poll, 600); };
    setTimeout(poll, 300);
    const done = (html) => {
      finished = true;
      prog.insertAdjacentHTML("beforeend", html);
      $("#e_done", box).hidden = false;
      $("#e_ok", box).onclick = () => { m.remove(); if (onSaved) onSaved(); else location.reload(); };
    };
    try {
      const r = await api(`/shares/${s.id}`, {method: "PUT", body});
      try { show(await api(`/shares/${s.id}/progress`), !r.error); } catch (e) { /* keep the last view */ }
      done(r.error ? `<p class="bad">Gespeichert, aber Einbinden fehlgeschlagen: ${esc(r.error)}</p>`
        : r.remounted ? `<p class="ok">✓ Jetzt ${r.share.read_only ? "nur lesen" : "beschreibbar"} – die Freigabe blieb eingebunden, ein Suchlauf läuft weiter.</p>`
        : `<p class="ok">✓ Eingebunden unter <code>${esc(r.share.mount_point)}</code>${r.moved != null ? ` – ${r.moved} Titel-Pfade angepasst` : ""}${r.rescan ? ". Der Suchlauf startet neu." : ""}</p>`);
    } catch (e) {
      try { show(await api(`/shares/${s.id}/progress`)); } catch (e2) { /* keep the last view */ }
      done(`<p class="bad">${esc(e.message)}</p>`);
    }
  };
}

async function browseDialog(input, opts = {}) {
  // Folder picker: mounted shares, local folders and "Netzwerk" (hosts -> shares -> folders).
  // shareOnly: only add a network share (no folder needed). nameInput: gets the folder name when empty.
  const m = document.createElement("div"); m.className = "modal picker-modal";
  m.innerHTML = `<div class="box picker"><h2>${opts.title || (opts.shareOnly ? "Netzwerkfreigabe hinzufügen" : "Ordner wählen")}</h2>
    <div class="row pick-head"><button id="bup" title="Eine Ebene höher">▲</button><button id="bhome" title="Zum Anfang">⌂</button><code id="bpath" style="flex:1;min-height:1.4em"></code><button id="bnew" title="Neuen Ordner hier anlegen (F7)" hidden>📁＋ Neuer Ordner</button><button id="bagain" title="Neu laden">⟳</button></div>
    <div id="bform"></div><div id="blist" class="pick-list"></div>
    <div class="row" style="margin-top:1em"><button class="primary" id="bselect">Auswählen</button><button id="bclose">Abbrechen</button><span id="bhint" class="hint"></span></div></div>`;
  document.body.appendChild(m);
  const list = $("#blist", m), pathEl = $("#bpath", m), form = $("#bform", m), hint = $("#bhint", m), sel = $("#bselect", m);
  const creds = {};            // host -> {username, password, domain} (only kept in this dialog)
  let probe = null;            // {token, spec, rel, path}
  let view = {kind: "root"};
  let chosen = null;           // () => Promise<string path> or null when nothing selectable here
  const item = (icon, label, extra, i) => `<div class="pick" data-i="${i}"><span class="pick-ico">${icon}</span><span class="pick-name">${label}</span>${extra ? `<span class="pick-extra">${extra}</span>` : ""}</div>`;
  const closeProbe = () => { if (probe) { fetch(`/api/network/probe/${probe.token}`, {method: "DELETE", keepalive: true}); probe = null; } };
  const finish = () => { closeProbe(); m.remove(); };
  const bind = (fn) => list.querySelectorAll(".pick[data-i]").forEach(el => el.onclick = () => fn(+el.dataset.i, el));
  const credForm = (host, msg, retry) => {
    const c = creds[host] || {};
    form.innerHTML = `<div class="pick-cred"><div class="bad">${esc(msg)}</div><div class="row">
      <input id="cu" placeholder="Benutzer" value="${esc(c.username || "")}" style="min-width:140px"><input id="cp" type="password" placeholder="Passwort" value="${esc(c.password || "")}" style="min-width:140px">
      <input id="cd" placeholder="Domäne (optional)" value="${esc(c.domain || "")}" style="min-width:120px"><button class="primary" id="clogin">Anmelden</button></div></div>`;
    const go = () => { creds[host] = {username: $("#cu", form).value || null, password: $("#cp", form).value || null, domain: $("#cd", form).value || null}; form.innerHTML = ""; retry(); };
    $("#clogin", form).onclick = go; form.querySelectorAll("input").forEach(i => i.onkeydown = e => { if (e.key === "Enter") go(); });
    $("#cu", form).focus();
  };

  const render = {
    async root() {
      closeProbe(); chosen = null; sel.textContent = "Auswählen"; sel.disabled = true;
      pathEl.textContent = "Start";
      const sh = await api("/shares");
      const mounted = sh.shares.filter(s => s.mounted);
      list.innerHTML = (mounted.length ? `<div class="pick-group">Eingebundene Freigaben</div>` : "")
        + mounted.map((s, i) => item("🗄️", esc(s.name), `<code>${esc(s.source)}</code>`, i)).join("")
        + `<div class="pick-group">Dieser Server</div>` + item("💻", "Alle Ordner", "<code>/</code>", mounted.length)
        + `<div class="pick-group">Netzwerk</div>` + item("🌐", "NAS / Server im Netzwerk suchen", "SMB &amp; NFS", mounted.length + 1);
      bind(i => i < mounted.length ? go({kind: "local", path: mounted[i].mount_point}) : i === mounted.length ? go({kind: "local", path: "/"}) : go({kind: "net"}));
    },
    async local(v) {
      closeProbe();
      const d = await api(`/browse?path=${encodeURIComponent(v.path)}`);
      view.path = d.path; pathEl.textContent = d.path;
      chosen = async () => d.path; sel.disabled = false; sel.textContent = "Diesen Ordner auswählen";
      list.innerHTML = d.entries.map((e, i) => item("📁", esc(e.name), "", i)).join("") || "<p class='muted'>Keine Unterordner</p>";
      bind(i => go({kind: "local", path: d.entries[i].path}));
    },
    async net(v) {
      closeProbe(); chosen = null; sel.disabled = true; sel.textContent = "Auswählen";
      pathEl.textContent = "Netzwerk";
      form.innerHTML = `<div class="row"><input id="nh" placeholder="Host, IP oder Subnetz (192.168.1.0/24)" style="flex:1;min-width:220px"><button id="nopen">Suchen</button></div>`;
      const open = () => { const x = $("#nh", form).value.trim(); if (!x) return; x.includes("/") ? go({kind: "net", subnet: x}) : go({kind: "host", host: x}); };
      $("#nopen", form).onclick = open; $("#nh", form).onkeydown = e => { if (e.key === "Enter") open(); };
      list.innerHTML = "<p class='muted'>Suche nach SMB-/NFS-Servern…</p>";
      const r = await api(`/network/hosts${v.subnet ? "?subnet=" + encodeURIComponent(v.subnet) : ""}`);
      const hosts = r.hosts.slice();
      for (const k of r.known) if (!hosts.some(h => h.ip === k || h.name === k)) hosts.push({ip: k, name: "", smb: true, nfs: false, known: true});
      list.innerHTML = hosts.map((h, i) => item("🖥️", `${esc(h.ip)}${h.name ? ` <span class="muted">${esc(h.name)}</span>` : ""}`, `${h.smb ? "<b>SMB</b> " : ""}${h.nfs ? "<b>NFS</b> " : ""}${h.known ? "<span class='ok'>bekannt</span>" : ""}`, i)).join("")
        || `<p class='muted'>Keine Server gefunden${r.subnets.length ? " in " + r.subnets.map(esc).join(", ") : ""}. Host, IP oder Subnetz oben eingeben.</p>`;
      if (r.subnets.length && hosts.length) list.insertAdjacentHTML("beforeend", `<p class="hint">Durchsucht: ${r.subnets.map(esc).join(", ")}</p>`);
      bind(i => go({kind: "host", host: hosts[i].ip, name: hosts[i].name}));
    },
    async host(v) {
      closeProbe(); chosen = null; sel.disabled = true; sel.textContent = "Auswählen";
      pathEl.textContent = v.name ? `${v.name} (${v.host})` : v.host;
      list.innerHTML = "<p class='muted'>Freigaben werden geladen…</p>";
      const r = await api("/network/shares", {method: "POST", body: {host: v.host, ...(creds[v.host] || {})}});
      const entries = [...r.smb.map(x => ({type: "smb", ...x})), ...r.nfs.map(x => ({type: "nfs", ...x}))];
      list.innerHTML = entries.map((e, i) => item("📂", esc(e.name), `<b>${e.type.toUpperCase()}</b> ${esc(e.comment || "")}${e.existing ? ` <span class='ok'>bereits eingebunden als ${esc(e.existing.name)}</span>` : ""}`, i)).join("")
        || `<p class='muted'>Keine Freigaben gefunden.</p>`;
      const errs = Object.entries(r.errors).filter(([k]) => !(k === "smb" && r.auth_required)).map(([k, e]) => `${k.toUpperCase()}: ${esc(e)}`);
      if (errs.length) list.insertAdjacentHTML("beforeend", `<p class="hint">${errs.join("<br>")}</p>`);
      if (r.auth_required) credForm(v.host, (r.errors.smb || "Anmeldung erforderlich") + " – SMB-Zugangsdaten für " + v.host + ":", () => go(v));
      bind(i => {
        const e = entries[i];
        if (e.existing && e.existing.mounted && !opts.shareOnly) return go({kind: "local", path: e.existing.mount_point});
        go({kind: "share", host: v.host, hostName: v.name, type: e.type, share: e.name, vers: e.vers, rel: ""});
      });
    },
    async share(v) {
      chosen = null; sel.disabled = true;
      // a device that answered only to SMB 1.0 (list_smb_shares) is mounted with it
      const spec = {host: v.host, type: v.type, share: v.share, ...(v.type === "smb" ? (creds[v.host] || {}) : {}), ...(v.vers ? {options: `vers=${v.vers}`} : {})};
      let d;
      if (!probe || probe.spec.host !== v.host || probe.spec.share !== v.share || probe.spec.type !== v.type) {
        closeProbe();
        list.innerHTML = "<p class='muted'>Freigabe wird verbunden…</p>";
        try { d = await api("/network/probe", {method: "POST", body: spec}); }
        catch (e) {
          list.innerHTML = "";
          if (v.type === "smb" && /Permission denied|Benutzername|Passwort|rc=32/.test(e.message)) return credForm(v.host, e.message, () => go(v));
          throw e;
        }
        probe = {token: d.token, spec, path: d.path};
      } else d = await api(`/network/probe/${probe.token}?path=${encodeURIComponent(v.rel || "")}`);
      view.rel = d.rel;
      pathEl.textContent = `${v.hostName || v.host} › ${v.share}${d.rel ? " › " + d.rel.replaceAll("/", " › ") : ""}`;
      list.innerHTML = d.dirs.map((e, i) => item("📁", esc(e.name), "", i)).join("") || "<p class='muted'>Keine Unterordner</p>";
      bind(i => go({...v, rel: d.dirs[i].rel}));
      sel.disabled = false; sel.textContent = opts.shareOnly ? "Diese Freigabe einbinden" : "Diesen Ordner auswählen";
      chosen = async () => {
        hint.textContent = "Freigabe wird dauerhaft eingebunden…"; sel.disabled = true;
        const r = await api(`/network/probe/${probe.token}/adopt`, {method: "POST", body: {subpath: opts.shareOnly ? "" : d.rel}});
        probe = null;
        return r.path;
      };
    },
  };
  // a folder that does not exist yet: create it right here (in local folders and mounted shares), then open it
  const newFolder = () => {
    if (view.kind !== "local" || !view.path) return;
    const here = view.path;
    form.innerHTML = `<div class="row pick-new"><input id="bnewname" placeholder="Name des neuen Ordners" style="flex:1;min-width:200px" spellcheck="false">
      <button class="primary" id="bnewok">Anlegen</button><button id="bnewx">Abbrechen</button></div><div class="bad" id="bnewerr"></div>`;
    const inp = $("#bnewname", form), err = $("#bnewerr", form);
    const make = async () => {
      const name = inp.value.trim();
      if (!name) { inp.focus(); return; }
      err.textContent = "";
      try { const r = await api("/move/mkdir", {method: "POST", body: {path: here, name}}); go({kind: "local", path: r.path}); }
      catch (e) { err.textContent = e.message; inp.focus(); }
    };
    $("#bnewok", form).onclick = make; $("#bnewx", form).onclick = () => { form.innerHTML = ""; };
    inp.onkeydown = e => { if (e.key === "Enter") make(); else if (e.key === "Escape") { e.stopPropagation(); form.innerHTML = ""; } };
    inp.focus();
  };
  const go = async (v) => {
    view = v; form.innerHTML = ""; hint.textContent = "";
    $("#bnew", m).hidden = true;
    try { await render[v.kind](v); $("#bnew", m).hidden = v.kind !== "local"; }
    catch (e) { if (v.initial) return go({kind: "root"}); list.innerHTML = `<p class="bad">${esc(e.message)}</p>`; chosen = null; sel.disabled = true; }
  };
  const up = () => {
    if (view.kind === "local") { const p = view.path.replace(/\/+$/, ""); const parent = p.includes("/") ? p.slice(0, p.lastIndexOf("/")) || "/" : "/"; return p === "/" || p === "" ? go({kind: "root"}) : go({kind: "local", path: parent}); }
    if (view.kind === "net") return opts.shareOnly ? go({kind: "net"}) : go({kind: "root"});
    if (view.kind === "host") return go({kind: "net"});
    if (view.kind === "share") { if (!view.rel) return go({kind: "host", host: view.host, name: view.hostName}); const r = view.rel.includes("/") ? view.rel.slice(0, view.rel.lastIndexOf("/")) : ""; return go({...view, rel: r}); }
  };
  $("#bup", m).onclick = up; $("#bhome", m).onclick = () => go(opts.shareOnly ? {kind: "net"} : {kind: "root"}); $("#bagain", m).onclick = () => go({...view}); $("#bclose", m).onclick = finish;
  $("#bnew", m).onclick = newFolder;
  m.addEventListener("keydown", e => { if (e.key === "F7") { e.preventDefault(); newFolder(); } });
  m.onclick = e => { if (e.target === m) finish(); };
  sel.onclick = async () => {
    if (!chosen) return;
    try {
      const path = await chosen();
      if (opts.shareOnly) { finish(); if (opts.onPick) opts.onPick(path); else location.reload(); return; }
      if (opts.onPick) opts.onPick(path);
      if (input) input.value = path;
      if (opts.nameInput && !opts.nameInput.value) opts.nameInput.value = path.replace(/\/+$/, "").split("/").pop() || "";
      finish();
    } catch (e) { hint.textContent = ""; sel.disabled = false; await uiAlert(e.message); }
  };
  go(opts.shareOnly ? {kind: "net"} : input && input.value ? {kind: "local", path: input.value, initial: true} : {kind: "root"});
}

// ---------------------------------------------------------------- library dialog (add / edit)

const LANGUAGES = [["de-DE", "Deutsch"], ["de-AT", "Deutsch (Österreich)"], ["de-CH", "Deutsch (Schweiz)"], ["en-US", "Englisch (USA)"], ["en-GB", "Englisch (UK)"],
  ["fr-FR", "Französisch"], ["it-IT", "Italienisch"], ["es-ES", "Spanisch"], ["nl-NL", "Niederländisch"], ["pl-PL", "Polnisch"], ["tr-TR", "Türkisch"], ["ja-JP", "Japanisch"]];
const RATING_COUNTRIES = [["", "Automatisch (aus der Sprache)"], ["AT", "Österreich"], ["DE", "Deutschland"], ["CH", "Schweiz"], ["US", "Vereinigte Staaten"],
  ["GB", "Vereinigtes Königreich"], ["FR", "Frankreich"], ["IT", "Italien"], ["ES", "Spanien"], ["NL", "Niederlande"]];
const NAMING_GUIDE = {
  movie: `<p>Ein Film pro Ordner, Ordner und Datei mit Titel und Jahr:</p><pre>Filme/
  Der Pate (1972)/
    Der Pate (1972).mkv
    Der Pate (1972)-trailer.mp4   ← optionaler Trailer
    poster.jpg  fanart.jpg        ← optionale Bilder</pre><p>Liegen mehrere Filme in einem Ordner, wird jede Datei ein eigener Film. Ordner <code>Extras</code>, <code>Featurettes</code> und <code>Trailers</code> werden nicht als Filme eingelesen.</p>`,
  tv: `<p>Jede Serie in einem eigenen Ordner, darunter Staffelordner, Episoden mit S01E02:</p><pre>Serien/
  Breaking Bad (2008)/
    Staffel 1/
      Breaking Bad - S01E01 - Pilot.mkv
      Breaking Bad - S01E02.mkv</pre><p>Ohne SxxEyy nimmt Laterna die Staffel aus dem Ordnernamen („Season 2“, „Staffel 2“, „2 - …“) und nummeriert die Dateien fortlaufend.</p>`,
  music: `<p>Laterna liest Interpret, Album, Titel und Nummer aus den Tags der Dateien. Fehlen Tags, gilt die Ordnerstruktur:</p><pre>Musik/
  Queen/
    A Night at the Opera (1975)/
      01 - Death on Two Legs.flac
      cover.jpg                  ← optionales Cover</pre><p>Ohne <code>cover.jpg</code> wird das eingebettete Cover der ersten Datei verwendet.</p>`,
  photo: `<p>Fotos erscheinen so, wie sie auf der Platte liegen. Jeder Ordner wird ein Album:</p><pre>Fotos/
  2024 Urlaub Kroatien/
    IMG_0001.jpg
  Familie/
    Weihnachten 2023/</pre><p>Unterstützt: JPG, PNG, GIF, WebP, BMP, TIFF, AVIF. HEIC-Bilder werden gelistet, aber nur Safari zeigt sie an.</p>`,
  other: `<p>Für Heimvideos, Aufnahmen und alles ohne Online-Daten. Ordner bleiben Ordner, jede Videodatei ist ein Eintrag:</p><pre>Videos/
  Hochzeit/
    Trauung.mp4
    Feier.mkv</pre>`,
  mixed: `<p>Serien und Filme gemischt in einer Mediathek. Lege darunter je einen Ordner <code>Serien</code> und <code>Filme</code> an:</p><pre>Zeichentrick/
  Serien/
    American Dad (2005)/
      Staffel 1/ …
  Filme/
    Der Lorax (2012).mkv</pre><p>Serien folgen der Serien-Logik (Staffeln/Folgen), Filme der Film-Logik. Ordner direkt unter dem Wurzelpfad (ohne <code>Serien</code>/<code>Filme</code>) werden als einzelne Serie behandelt.</p>`,
};

function libraryDialog(lib, opts = {}) {
  // Add: 1. Quelle (network share NFS/SMB or local folder) -> 2. Typ + name + path inside the source -> 3. Erweitert.
  // Edit: Allgemein (type, name, paths) -> Erweitert.
  const edit = !!lib;
  const st = {
    type: lib ? lib.type : null, name: lib ? lib.name : "", language: lib ? (lib.language || "") : "",
    folders: lib ? [...lib.folders] : [], options: lib ? {...lib.options} : {}, icon: lib ? (lib.icon || "") : "", custom: lib ? !!lib.icon : false, allow_upload: lib ? !!lib.allow_upload : false, step: 0, nameTouched: edit,
    source: null,     // {kind: "share"|"local", root, label}
  };
  const m = document.createElement("div"); m.className = "modal libmodal";
  const stepNames = edit ? [["list", "Allgemein"], ["gear", "Erweitert"]] : [["folder", "Quelle"], ["list", "Typ auswählen"], ["gear", "Erweitert"]];
  m.innerHTML = `<div class="lbox" role="dialog" aria-modal="true">
    <div class="lhead">${edit ? ICON.pencil : ICON.plus}<h2>${edit ? esc(lib.name) + " bearbeiten" : "Füge eine Mediathek hinzu"}</h2><button class="lx" title="Schließen">✕</button></div>
    <div class="lbody"><nav class="lsteps">${stepNames.map(([ico, label], i) => `<a data-step="${i}">${ICON[ico]}<span>${label}</span></a>`).join("")}</nav>
      <div class="lcontent"></div></div>
    <div class="lfoot"><span class="lerr bad"></span><button class="lcancel">Abbrechen</button><button class="lback">Zurück</button><button class="primary lnext"></button></div></div>`;
  document.body.appendChild(m);
  const content = $(".lcontent", m), next = $(".lnext", m), back = $(".lback", m), err = $(".lerr", m);
  const close = () => { m.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = e => { if (e.key === "Escape" && !document.querySelector(".modal.picker-modal")) close(); };
  document.addEventListener("keydown", onKey);
  $(".lx", m).onclick = close; $(".lcancel", m).onclick = close;
  m.onclick = e => { if (e.target === m) close(); };
  let meta = null, shares = null, rootDirs = null;
  const IDX = edit ? {general: 0, adv: 1} : {source: 0, general: 1, adv: 2};
  const reachable = i => edit || i === 0 || (i === 1 && st.source) || (i === 2 && st.source && st.type && st.folders.length);
  const defaults = t => ({scanner: Object.keys(meta.scanners[t])[0], agent: t === "movie" || t === "tv" || t === "mixed" ? "tmdb" : "local", visibility: "all", trailers: true, rating_country: "", auto_scan: true, auto_optimize: true});
  const loadRootDirs = async () => {
    rootDirs = null;
    if (!st.source || st.source.kind !== "share") return;
    try { rootDirs = (await api(`/folders/assign?path=${encodeURIComponent(st.source.root)}`)).dirs; } catch { rootDirs = []; }
  };
  const suggestPath = () => {
    // pick the subfolder of the source that fits the type ("Filme" for movies, ...), else the source root
    if (!st.source || st.folders.length) return;
    const hit = (rootDirs || []).find(d => d.suggested === st.type && !d.library);
    if (hit) st.folders = [hit.path];
    else if (st.source.kind === "share") st.folders = [st.source.root];
  };

  let allLibs = null;
  const viewSource = async () => {
    if (!shares) { content.innerHTML = "<p class='muted'>Lade Freigaben…</p>"; [shares, allLibs] = await Promise.all([api("/shares").then(r => r.shares), api("/libraries?all=1")]); }
    const usedBy = sh => allLibs.filter(l => l.folders.some(f => f === sh.mount_point || f.startsWith(sh.mount_point + "/"))).map(l => l.name);
    const card = (i, ico, title, sub, extra = "") => `<div class="lsrc ${st.source && st.source.key === i ? "on" : ""}" data-src="${i}" role="button" tabindex="0">${ico}<span class="lsrctext"><b>${title}</b><span>${sub}</span></span>${extra}</div>`;
    const actions = sh => `<span class="lsrcact"><button data-sedit="${sh.id}" title="Freigabe bearbeiten">${ICON.pencil}</button><button data-sdel="${sh.id}" title="Freigabe entfernen">✕</button></span>`;
    content.innerHTML = `<p class="lq">Wo liegen die Medien?</p>
      <div class="lsrcs">
        <div class="lsrchead">Netzwerkfreigaben (NFS / SMB)</div>
        ${shares.map(s => { const u = usedBy(s); return card("share:" + s.id, ICON.folder, esc(s.name),
          `${s.type.toUpperCase()} · <code>${esc(s.source)}</code>${u.length ? ` · genutzt von ${u.map(esc).join(", ")}` : ""}`,
          (s.mounted ? "" : `<span class="bad lsrcwarn">getrennt</span>`) + actions(s)); }).join("") || `<p class="hint">Noch keine Freigabe eingebunden.</p>`}
        <div class="lsrc add" data-src="new" role="button" tabindex="0">${ICON.plus}<span class="lsrctext"><b>Netzwerkfreigabe einbinden</b><span>NAS oder Server im Netzwerk suchen und die Freigabe (NFS/SMB) einbinden</span></span></div>
        <div class="lsrchead">Dieser Server</div>
        ${card("local", ICON.tv, "Lokaler Ordner", "Ordner auf dem Server bzw. im Container, z. B. <code>/data/movies</code>")}
      </div>`;
    content.querySelectorAll("[data-sedit]").forEach(b => b.onclick = e => {
      e.stopPropagation();
      shareDialog(shares.find(x => x.id === +b.dataset.sedit), async () => { shares = null; await viewSource(); });
    });
    content.querySelectorAll("[data-sdel]").forEach(b => b.onclick = async e => {
      e.stopPropagation(); err.textContent = "";
      const sh = shares.find(x => x.id === +b.dataset.sdel);
      if (!await uiConfirm(`Freigabe „${sh.name}“ entfernen? Laterna trennt die Verbindung, die Dateien auf dem NAS bleiben unberührt.`)) return;
      try {
        await api(`/shares/${sh.id}`, {method: "DELETE"});
        if (st.source && st.source.key === "share:" + sh.id) { st.source = null; st.folders = []; }
        shares = null; await render();
      } catch (ex) { err.textContent = ex.message; }
    });
    content.querySelectorAll(".lsrc").forEach(b => b.onkeydown = e => { if (e.key === "Enter") b.click(); });
    content.querySelectorAll(".lsrc").forEach(b => b.onclick = async () => {
      const k = b.dataset.src;
      if (k !== "new") { content.querySelectorAll(".lsrc").forEach(x => x.classList.toggle("on", x === b)); err.textContent = "Einen Moment…"; }
      if (k === "new") {
        browseDialog(null, {shareOnly: true, onPick: async () => { shares = null; await viewSource();
          const latest = shares.slice().sort((a, b) => b.id - a.id)[0]; if (latest) choose("share:" + latest.id); }});
        return;
      }
      choose(k);
    });
  };
  const choose = async (k) => {
    if (k === "local") st.source = {key: k, kind: "local", root: "/", label: "Lokaler Ordner"};
    else {
      const s = shares.find(x => "share:" + x.id === k);
      if (!s.mounted) {
        err.textContent = "Freigabe wird eingebunden…";
        try { await api(`/shares/${s.id}/mount`, {method: "POST"}); shares = null; err.textContent = ""; await viewSource(); return choose(k); }
        catch (e) { err.textContent = e.message; return; }
      }
      st.source = {key: k, kind: "share", root: s.mount_point, label: s.name};
    }
    st.folders = [];
    // gleich weiter zum nächsten Schritt; die Ordner der Freigabe kommen nach (ein träges NAS braucht dafür bis zu einer Minute)
    err.textContent = ""; st.step = IDX.general; rootDirs = null; render();
    const src = st.source;
    await loadRootDirs();
    if (st.source !== src || st.step !== IDX.general) return;
    suggestPath();
    const typing = document.activeElement && m.contains(document.activeElement) && /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName);
    if (!typing) render();
  };

  const viewGeneral = () => {
    const tiles = Object.entries(LIB_TYPES).map(([t, label]) => `<button class="ltype ${!st.custom && st.type === t ? "on" : ""}" data-type="${t}">${ICON[t]}<span>${label}</span></button>`).join("") + `<button class="ltype ${st.custom ? "on" : ""}" data-type="__custom__">${ICON.plus}<span>Eigene</span></button>`;
    const chips = st.source && rootDirs && rootDirs.length ? `<div class="lchips"><span class="hint">Ordner in ${esc(st.source.label)}:</span>${rootDirs.map(d =>
      `<button class="lchip ${st.folders.includes(d.path) ? "on" : ""}" data-path="${esc(d.path)}" ${d.library ? `disabled title="gehört zu „${esc(d.library.name)}“"` : ""}>${esc(d.name)}</button>`).join("")}</div>`
      : st.source && st.source.kind === "share" && rootDirs === null ? `<p class="hint">Ordner in ${esc(st.source.label)} werden geladen…</p>` : "";
    content.innerHTML = `${edit ? "" : `<p class="lq">Wähle den Typ der Mediathek aus.</p>`}
      <div class="ltypes ${edit ? "small" : ""}">${tiles}</div>
      ${st.type ? `<div class="lform">
        <label>Name der Mediathek</label><input id="lname" value="${esc(st.name)}" maxlength="60">
        <label>Symbol${st.icon ? " – " + ((LIBICONS.find(x => x[0] === st.icon) || ["", ""])[1]) : ""}</label><div class="iconpick">${LIBICONS.map(([k, lbl]) => `<button type="button" class="iconopt ${(st.icon || st.type) === k ? "on" : ""}" data-icon="${k}" title="${lbl}">${ICON[k] || ICON.other}</button>`).join("")}</div>
        ${st.type !== "photo" ? `<label>Sprache${st.type === "music" ? "" : " der Metadaten"}</label><select id="llang"><option value="">Standard (${esc(meta.default_language)})</option>${LANGUAGES.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>` : ""}
        <label>Pfad${st.folders.length > 1 ? "e" : ""}${st.source ? ` <span class="hint">(Quelle: ${esc(st.source.label)})</span>` : ""}</label>
        <div class="lpaths">${(st.folders.length ? st.folders : [""]).map((f, i) => `<div class="lpath"><input data-pi="${i}" value="${esc(f)}" placeholder="${esc(st.source ? st.source.root : "/")}">
          <button data-browse="${i}" title="Ordner wählen">${ICON.folder} Durchsuchen</button>${st.folders.length > 1 ? `<button data-rm="${i}" title="Entfernen">✕</button>` : ""}</div>`).join("")}</div>
        ${chips}
        <p class="lsmall"><a href="#" class="laddpath">+ weiteren Ordner hinzufügen</a> · <a href="#" class="lguide">Anleitung zur Benennung der Medien</a></p>
        <div class="lguidebox" hidden>${NAMING_GUIDE[st.type] || ""}</div>
        ${edit && st.type !== lib.type ? `<p class="bad">Beim Typwechsel werden alle Einträge dieser Mediathek entfernt und neu eingelesen. Die Dateien bleiben erhalten.</p>` : ""}</div>` : ""}`;
    content.querySelectorAll(".ltype").forEach(b => b.onclick = () => {
      const t = b.dataset.type;
      if (t === "__custom__") { if (!st.custom) { st.type = "mixed"; st.options = {...defaults("mixed")}; } st.custom = true; render(); return; }
      st.custom = false;
      if (!st.nameTouched || Object.values(LIB_TYPES).includes(st.name)) st.name = LIB_TYPES[t];
      if (t !== st.type) st.options = {...defaults(t), ...(edit && t === lib.type ? lib.options : {})};
      st.type = t; suggestPath(); render();
    });
    const n = $("#lname", m); if (n) n.oninput = () => { st.name = n.value; st.nameTouched = true; };
    content.querySelectorAll("[data-icon]").forEach(b => b.onclick = () => { st.icon = b.dataset.icon === st.type ? "" : b.dataset.icon; render(); });
    const l = $("#llang", m); if (l) { l.value = st.language; l.onchange = () => st.language = l.value; }
    const setFolder = (i, v) => { v = v.trim(); if (i >= st.folders.length) st.folders.push(v); else st.folders[i] = v; st.folders = st.folders.filter(Boolean); };
    content.querySelectorAll("[data-pi]").forEach(inp => inp.onchange = () => { setFolder(+inp.dataset.pi, inp.value); render(); });
    content.querySelectorAll("[data-pi]").forEach(inp => inp.oninput = () => { next.disabled = !(st.type && (st.folders.length || inp.value.trim())); });
    content.querySelectorAll("[data-browse]").forEach(b => b.onclick = () => {
      const i = +b.dataset.browse, start = document.createElement("input");
      start.value = st.folders[i] || (st.source ? st.source.root : "/");
      browseDialog(start, {onPick: p => { setFolder(i, p); render(); }});
    });
    content.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { st.folders.splice(+b.dataset.rm, 1); render(); });
    content.querySelectorAll(".lchip").forEach(b => b.onclick = () => {
      const p = b.dataset.path;
      st.folders = st.folders.includes(p) ? st.folders.filter(f => f !== p) : (st.folders.length === 1 && st.folders[0] === (st.source && st.source.root) ? [p] : [...st.folders, p]);
      render();
    });
    const ap = $(".laddpath", m); if (ap) ap.onclick = e => { e.preventDefault(); const start = document.createElement("input"); start.value = st.source ? st.source.root : "/";
      browseDialog(start, {onPick: p => { if (!st.folders.includes(p)) st.folders.push(p); render(); }}); };
    const g = $(".lguide", m); if (g) g.onclick = e => { e.preventDefault(); const box = $(".lguidebox", m); box.hidden = !box.hidden; };
  };

  const viewAdvanced = () => {
    const o = st.options, t = st.type;
    const sel = (id, label, choices, value, hint = "") => `<div class="lrow"><label for="${id}">${label}</label><select id="${id}">${choices.map(([v, l]) => `<option value="${v}" ${String(v) === String(value) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>${hint ? `<p class="hint">${hint}</p>` : ""}`;
    const chk = (id, label, value, hint = "") => `<label class="lchk"><input type="checkbox" id="${id}" ${value ? "checked" : ""}> ${label}</label>${hint ? `<p class="hint">${hint}</p>` : ""}`;
    content.innerHTML = `<div class="ladv">
      ${sel("o_scanner", "Scanner", Object.entries(meta.scanners[t]), o.scanner)}
      ${t === "movie" || t === "tv" ? sel("o_agent", "Agent", [["tmdb", "The Movie Database (TMDB)"], ["local", "Nur lokale Daten (NFO, Bilder im Ordner)"]], o.agent,
        "TMDB liefert Poster, Hintergründe, Beschreibungen, Bewertungen und Altersfreigaben. Dafür ist ein TMDB-API-Key in den Einstellungen nötig.") : ""}
      ${sel("o_visibility", "Sichtbarkeit", [["all", "In der Startseite und globaler Suche"], ["search", "Nur in der globalen Suche"], ["hidden", "Aus Startseite und Suche ausschließen"]], o.visibility,
        "Schränke ein, wo Inhalte dieser Mediathek erscheinen sollen.")}
      ${t === "music" ? chk("o_book", "Hörbuch-Modus", o.audiobook ?? st.icon === "book", "Wiedergabe als Hörbuch: Kapitel, Abspieltempo, Sleep-Timer, 15 s zurück / 10 s vor, und der Fortschritt wird gespeichert (Weiterhören auf jedem Gerät). Ohne Auswahl gilt er automatisch bei Mediatheken mit dem Symbol „Buch“.") : ""}
      ${t === "movie" ? chk("o_trailers", "Filmtrailer aktivieren", o.trailers, "In dieser Mediathek dürfen Trailer vor Filmen abgespielt werden (lokale Datei „Filmname-trailer.mp4“ oder Ordner „Trailers“ neben dem Film).") : ""}
      ${t === "movie" || t === "tv" ? sel("o_country", "Land der Altersfreigaben", RATING_COUNTRIES, o.rating_country,
        "Dies bestimmt, welche Altersfreigaben benutzt werden. Nach dem Ändern werden die Metadaten neu geladen.") : ""}
      ${chk("o_auto", "Automatisch aktualisieren", o.auto_scan, "Die Mediathek wird beim Start und regelmäßig nach neuen Dateien durchsucht.")}
        ${chk("o_opt", "Automatisch optimieren", o.auto_optimize !== false, "Dateien, die ein Gerät nicht direkt abspielen kann, werden nachts in eine optimierte Version (TV 1080p) umgewandelt.")}
        ${chk("o_upload", "Hochladen erlauben", st.allow_upload, "Diese Mediathek steht unter „Hochladen“ als Ziel zur Auswahl (für Admins; andere Benutzer laden in die Mediathek, die ihnen zugewiesen ist).")}</div>`;
    const bind = (id, key, fn = el => el.value) => { const el = $("#" + id, m); if (el) el.onchange = () => o[key] = fn(el); };
    bind("o_scanner", "scanner"); bind("o_agent", "agent"); bind("o_visibility", "visibility"); bind("o_country", "rating_country");
    bind("o_trailers", "trailers", el => el.checked); bind("o_auto", "auto_scan", el => el.checked); bind("o_opt", "auto_optimize", el => el.checked);
    bind("o_book", "audiobook", el => el.checked);
    { const up = $("#o_upload", m); if (up) up.onchange = () => st.allow_upload = up.checked; }
  };

  const save = async () => {
    err.textContent = "";
    content.querySelectorAll("[data-pi]").forEach(inp => { const i = +inp.dataset.pi, v = inp.value.trim(); if (v) { if (i >= st.folders.length) st.folders.push(v); else st.folders[i] = v; } });
    st.folders = [...new Set(st.folders.filter(Boolean))];
    if (!st.type) { st.step = IDX.general; render(); err.textContent = "Bitte einen Typ wählen"; return; }
    if (!st.name.trim()) { st.step = IDX.general; render(); err.textContent = "Bitte einen Namen eingeben"; return; }
    if (!st.folders.length) { st.step = IDX.general; render(); err.textContent = "Bitte einen Pfad angeben"; return; }
    if (edit && st.type !== lib.type && !await uiConfirm("Typ ändern? Alle Einträge werden entfernt und neu eingelesen (Dateien bleiben erhalten).")) return;
    next.disabled = true;
    try {
      const body = {name: st.name, type: st.type, folders: st.folders, language: st.language, options: st.options, icon: st.icon || null, allow_upload: st.allow_upload};
      if (edit) await api(`/libraries/${lib.id}`, {method: "PUT", body}); else await api("/libraries", {method: "POST", body});
      close();
      if (opts.onSaved) opts.onSaved(); else location.reload();
    } catch (e) { err.textContent = e.message; next.disabled = false; }
  };
  const render = async () => {
    m.querySelectorAll(".lsteps a").forEach(a => { const i = +a.dataset.step; a.classList.toggle("on", i === st.step); a.classList.toggle("off", !reachable(i)); });
    back.hidden = edit || st.step === 0;
    back.onclick = () => { st.step -= 1; render(); };
    if (edit) { next.textContent = "Änderungen speichern"; next.disabled = !st.type || !st.folders.length; next.onclick = save; }
    else if (st.step === IDX.source) { next.textContent = "Weiter"; next.disabled = !st.source; next.onclick = () => { st.step = IDX.general; render(); }; }
    else { next.textContent = "Mediathek hinzufügen"; next.disabled = !st.type || !st.folders.length; next.onclick = save; }
    try {
      if (!edit && st.step === IDX.source) await viewSource();
      else if (st.step === IDX.general) viewGeneral();
      else viewAdvanced();
    } catch (e) { content.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
  };
  m.querySelectorAll(".lsteps a").forEach(a => a.onclick = () => { const i = +a.dataset.step; if (reachable(i)) { st.step = i; err.textContent = ""; render(); } });
  content.innerHTML = "<p class='muted'>Lade…</p>";
  api("/libraries/meta").then(x => { meta = x; render(); }).catch(e => content.innerHTML = `<p class="bad">${esc(e.message)}</p>`);
}

// ---------------------------------------------------------------- base folder: assign subfolders to library types

function assignDialog(path, opts = {}) {
  const m = document.createElement("div"); m.className = "modal libmodal";
  m.innerHTML = `<div class="lbox abox" role="dialog" aria-modal="true">
    <div class="lhead">${ICON.folder}<h2>Unterordner zuordnen</h2><button class="lx" title="Schließen">✕</button></div>
    <div class="acontent"><p class="lq">Lege fest, was in den Unterordnern liegt. Für jeden zugeordneten Ordner entsteht eine eigene Mediathek.</p>
      <div class="row apath"><button class="aup" title="Eine Ebene höher">▲</button><code class="acur"></code></div><div class="alist"></div></div>
    <div class="lfoot"><span class="lerr bad"></span><button class="lcancel">Abbrechen</button><button class="primary asave">Mediatheken anlegen</button></div></div>`;
  document.body.appendChild(m);
  const list = $(".alist", m), save = $(".asave", m), err = $(".lerr", m);
  const choice = {};   // path -> {type, name}
  let view = null;
  const close = (saved) => { m.remove(); if (saved && opts.onSaved) opts.onSaved(); else if (!saved && opts.onCancel) opts.onCancel(); };
  $(".lx", m).onclick = () => close(false); $(".lcancel", m).onclick = () => close(false);
  const count = () => Object.values(choice).filter(c => c.type).length;
  const updateBtn = () => { const n = count(); save.disabled = !n; save.textContent = n ? `${n} ${n === 1 ? "Mediathek" : "Mediatheken"} anlegen` : "Mediatheken anlegen"; };
  const opt = (v, cur) => `<option value="${v}" ${v === cur ? "selected" : ""}>${v ? LIB_TYPES[v] : "Nicht verwenden"}</option>`;
  const load = async (p) => {
    list.innerHTML = "<p class='muted'>Lade…</p>"; err.textContent = "";
    try { view = await api(`/folders/assign?path=${encodeURIComponent(p)}`); } catch (e) { list.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
    $(".acur", m).textContent = view.path + (view.share ? `  (Freigabe ${view.share.name})` : "");
    $(".aup", m).disabled = !view.parent || (view.share && view.path === view.share.mount_point);
    list.innerHTML = (view.self_library ? `<p class="hint">Dieser Ordner selbst ist schon die Mediathek „${esc(view.self_library.name)}“.</p>` : "")
      + (view.dirs.map((d, i) => {
        if (d.library) return `<div class="arow done">${ICON.folder}<span class="aname">${esc(d.name)}</span><span class="ahint">Mediathek „${esc(d.library.name)}“ · ${LIB_TYPES[d.library.type]}</span></div>`;
        const c = choice[d.path] || (choice[d.path] = {type: d.suggested || "", name: d.name});
        return `<div class="arow" data-i="${i}">${ICON.folder}<span class="aname">${d.has_subdirs ? `<a href="#" class="aopen" title="Unterordner anzeigen">${esc(d.name)} ›</a>` : esc(d.name)}</span>
          <select class="atype">${["", ...Object.keys(LIB_TYPES)].map(v => opt(v, c.type)).join("")}</select>
          <input class="alname" value="${esc(c.name)}" placeholder="Name der Mediathek" ${c.type ? "" : "disabled"}></div>`;
      }).join("") || "<p class='muted'>Keine Unterordner.</p>");
    list.querySelectorAll(".arow[data-i]").forEach(row => {
      const d = view.dirs[+row.dataset.i], c = choice[d.path];
      const sel = $(".atype", row), nm = $(".alname", row);
      sel.onchange = () => { c.type = sel.value; nm.disabled = !c.type; updateBtn(); };
      nm.oninput = () => c.name = nm.value;
      const o = $(".aopen", row); if (o) o.onclick = e => { e.preventDefault(); load(d.path); };
    });
    updateBtn();
  };
  $(".aup", m).onclick = () => view && view.parent && load(view.parent);
  save.onclick = async () => {
    const assignments = Object.entries(choice).filter(([, c]) => c.type).map(([path, c]) => ({path, type: c.type, name: c.name}));
    save.disabled = true;
    try {
      const r = await api("/folders/assign", {method: "POST", body: {assignments}});
      close(true);
      if (!opts.onSaved) await uiAlert(`${r.created.length} Mediatheken angelegt, der Scan läuft.`);
    } catch (e) { err.textContent = e.message; save.disabled = false; }
  };
  load(path);
}


// ---------------------------------------------------------------- server setup wizard

const DEVICES_SVG = `<svg viewBox="0 0 260 170" class="devices" aria-hidden="true" fill="none" stroke="#cfd2d6" stroke-width="2">
  <rect x="22" y="6" width="34" height="58" rx="5"/><path d="M34 12h10M37 58h4"/><path d="M34 28l8 7-8 7" stroke="var(--accent)" stroke-width="4"/>
  <rect x="6" y="96" width="92" height="66" rx="5"/><rect x="18" y="104" width="68" height="50"/><path d="M45 118l10 11-10 11" stroke="var(--accent)" stroke-width="5"/>
  <rect x="122" y="40" width="132" height="86" rx="3"/><rect x="128" y="46" width="120" height="74"/><path d="M168 130h40v6h-40z"/><path d="M180 66l16 17-16 17" stroke="var(--accent)" stroke-width="6"/></svg>`;

function wizardFrame(app, title, stepIdx, labels) {
  app.innerHTML = `<div class="wbox"><img src="/static/logo.svg?v=4" alt="" class="wlogo"><h1>${esc(title)}</h1>
    ${labels ? `<div class="wsteps"><div class="wbar"><i style="width:${(stepIdx + 1) / labels.length * 100}%"></i></div>${labels.map((l, i) => `<span class="${i === stepIdx ? "on" : ""}">${l}</span>`).join("")}</div>` : ""}
    <div class="wcontent"></div><div class="wfoot"></div></div>`;
  return [$(".wcontent", app), $(".wfoot", app)];
}

// Ladebalken für den Mediathek-Scan im Assistenten (nur als Hinweis): Mediathek x von y, dann Dateien lesen und Infos von TMDB.
// onDone wird einmal aufgerufen, wenn ein beobachteter Scan fertig ist (zweimal hintereinander „läuft nicht“: zwischen zwei
// Mediatheken ist der Scan kurz aus).
function scanProgress(el, onDone) {
  el.innerHTML = `<div class="wscanbar" hidden><b class="wsbtitle">Scan der Mediatheken</b><span class="wsbsub">Neue Sender, Studios und Genres kommen automatisch dazu.</span>
    <div class="wsbtrack"><i></i></div><p class="hint"></p></div>`;
  const bar = $(".wscanbar", el), fill = $("i", bar), text = $("p", bar);
  let seen = false, idle = 0;
  const poll = async () => {
    if (!document.body.contains(el)) return;
    const s = await api("/scan/status").catch(() => null);
    if (s && s.running) {
      seen = true; idle = 0; bar.hidden = false; bar.classList.remove("done");
      const n = s.lib_total || 1, i = Math.min(s.lib_index || 0, n - 1);
      const meta = s.phase === "metadata", frac = meta ? .3 + .7 * (s.total ? s.done / s.total : 0) : .1;
      fill.style.width = Math.round((i + frac) / n * 100) + "%";
      bar.classList.toggle("busy", !meta);
      text.textContent = `${n > 1 ? `Mediathek ${i + 1} von ${n}` : "Mediathek"}: ${s.library || ""} · ${meta ? `Infos von TMDB: ${s.done || 0} von ${s.total || 0} Titeln` : `Dateien werden gelesen${s.progress ? " (" + s.progress + ")" : ""}`}`;
    } else if (seen && ++idle >= 2) {
      seen = false; bar.classList.remove("busy"); bar.classList.add("done"); fill.style.width = "100%";
      text.textContent = "Alle Mediatheken sind eingelesen.";
      if (onDone) onDone();
    }
    setTimeout(poll, 2500);
  };
  poll();
}

// Abschluss der Servereinrichtung: wo sich alles später wieder ändern lässt
function wizardSummary(onDone) {
  const rows = [
    ["Servername", "Einstellungen › Server › System › Allgemein"],
    ["Fernzugriff &amp; öffentliche Adresse", "Einstellungen › Server › Zugriff &amp; Geräte › Fernzugriff"],
    ["TMDB-Key, Sonarr, Radarr &amp; Co.", "Einstellungen › Server › Medien › Metadaten &amp; Dienste"],
    ["Mediatheken &amp; Ordner", "Einstellungen › Server › Medien › Mediatheken"],
    ["Netzwerkfreigaben (NAS)", "Einstellungen › Server › Zugriff &amp; Geräte › Netzwerk &amp; Freigaben"],
    ["Transcoder &amp; Grafikchip", "Einstellungen › Server › System › Transcoder"],
    ["E-Mail", "Einstellungen › Server › System › E-Mail"],
    ["Startbildschirm &amp; Bildschirmschoner", "Einstellungen › Haushalt › Startbildschirm bzw. Bildschirmschoner"],
    ["Wechselnde Bilder", "Einstellungen › Server › Medien › Wechselnde Bilder"],
    ["Sender, Studios &amp; Genre", "Einstellungen › Mein Konto › Sender, Studios &amp; Genre"],
    ["Seitenleiste", "Einstellungen › Mein Konto › Profil &amp; Sicherheit › Seitenleiste anpassen"],
  ];
  const m = document.createElement("div"); m.className = "modal";
  m.innerHTML = `<div class="box wsummary"><h2>Alles eingerichtet</h2>
    <p>Du kannst jede dieser Einstellungen später wieder ändern. Die Einstellungen öffnest du über dein Profilbild oben rechts.</p>
    <table class="wsumtable">${rows.map(([a, b]) => `<tr><th>${a}</th><td>${b}</td></tr>`).join("")}</table>
    <p class="hint">Offene Punkte der Einrichtung zeigt dir außerdem das Dashboard (Einstellungen › Server › Übersicht › Dashboard).</p>
    <div class="row" style="justify-content:flex-end"><button class="primary" id="wsumok">Verstanden</button></div></div>`;
  document.body.appendChild(m);
  $("#wsumok", m).onclick = () => { m.remove(); onDone(); };
}

async function serverWizard(app) {
  const labels = ["Name", "Metadaten", "Mediathek", "Dienste", "Transcoder", "E-Mail", "Aussehen", "Startseite", "Fertig"];
  const el = $("#app");
  const st = {step: 0, name: LATERNA.server === "Laterna" ? "" : LATERNA.server, remote: el.dataset.remote === "1", url: el.dataset.publicUrl || ""};
  const finish = async (target) => {
    await api("/setup/done", {method: "POST"});
    location.href = target || (LATERNA.prefs.web_setup_done ? "/" : "/setup/web");
  };
  $("#wizclose").onclick = () => finish("/");
  let installEvt = null;
  window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); installEvt = e; });
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const render = async () => {
    const [c, f] = wizardFrame(app, "Servereinrichtung", st.step, labels);
    if (st.step === 0) {
      c.innerHTML = `<p class="wtext">Gib deinem Server einen benutzerfreundlichen Namen, damit er in Laterna und im Netzwerk einfach identifiziert werden kann.</p>
        <input id="wname" class="winput" value="${esc(st.name)}" placeholder="z. B. Wohnzimmer-Server" maxlength="60">
        <label class="wcheck"><input type="checkbox" id="wremote" ${st.remote ? "checked" : ""}> Erlaube mir Zugriff auf meine Medien von außerhalb meines Heimnetzwerkes</label>
        <p class="wtext muted">Laterna beantwortet dann auch Anfragen aus dem Internet. Damit das klappt, brauchst du eine Portweiterleitung im Router oder einen Reverse Proxy mit HTTPS. Ohne Haken ist Laterna nur im Heimnetz und per VPN erreichbar. Bedenke: dieser Computer muss eingeschaltet sein, damit du auf deine Medien zugreifen kannst.</p>
        <div id="wurlbox" ${st.remote ? "" : "hidden"}><label class="wlabel">Öffentliche Adresse (optional, für Einladungslinks und die Anmeldung mit Google/Apple)</label>
        <input id="wurl" class="winput" value="${esc(st.url)}" placeholder="https://laterna.deine-domain.at"></div>
        <p class="bad" id="werr"></p>`;
      f.innerHTML = `<button class="primary" id="wnext">Weiter</button>`;
      const n = $("#wname", c); n.focus();
      $("#wremote", c).onchange = e => { st.remote = e.target.checked; $("#wurlbox", c).hidden = !st.remote; };
      $("#wnext", f).onclick = async () => {
        st.name = n.value.trim(); st.url = $("#wurl", c).value.trim();
        try { await api("/setup/server", {method: "POST", body: {server_name: st.name, remote_access: st.remote, public_url: st.url}}); st.step = 1; render(); }
        catch (e) { $("#werr", c).textContent = e.message; }
      };
      n.onkeydown = e => { if (e.key === "Enter") $("#wnext", f).click(); };
    } else if (st.step === 1) {
      // TMDB: posters, descriptions, cast - the key is free, without it Laterna only shows stills from the videos
      const cur = await api("/settings");
      c.innerHTML = `<h3 class="wh">Poster und Beschreibungen</h3>
        <p class="wtext">Laterna holt Poster, Beschreibungen, Besetzung und Trailer von <b>The Movie Database (TMDB)</b>. Dafür brauchst du einen kostenlosen API-Key:</p>
        <ol class="wtext"><li>Auf <a href="https://www.themoviedb.org/signup" target="_blank" rel="noopener">themoviedb.org</a> ein Konto anlegen.</li>
          <li>Unter <a href="https://www.themoviedb.org/settings/api" target="_blank" rel="noopener">Einstellungen › API</a> einen Key anfordern (Zweck: privat).</li>
          <li>Den „API-Schlüssel“ oder das „API-Lesezugriffstoken“ hier einfügen.</li></ol>
        <input id="wtmdb" class="winput secret" autocomplete="off" spellcheck="false" data-lpignore="true" data-1p-ignore
          placeholder="${cur.tmdb_active ? (cur.tmdb_api_key_env ? "per Umgebungsvariable gesetzt – leer lassen = unverändert" : "gespeichert – leer lassen = unverändert") : "TMDB-API-Key"}">
        <p class="wtext muted">Ohne Key funktioniert Laterna auch, zeigt dann aber nur Standbilder aus den Videos. Du kannst ihn jederzeit unter Einstellungen › Metadaten &amp; Dienste nachtragen, dort lassen sich auch Sonarr, Radarr und Co. verbinden.</p>
        <p id="wtmsg"></p>`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">${cur.tmdb_active ? "Weiter" : "Weiter ohne Key"}</button>`;
      const inp = $("#wtmdb", c), msg = $("#wtmsg", c), next = $("#wnext", f);
      inp.oninput = () => { next.textContent = inp.value.trim() || cur.tmdb_active ? "Weiter" : "Weiter ohne Key"; msg.textContent = ""; };
      inp.onkeydown = e => { if (e.key === "Enter") next.click(); };
      $("#wback", f).onclick = () => { st.step = 0; render(); };
      next.onclick = async () => {
        const key = inp.value.trim();
        if (key) {
          next.disabled = true; msg.className = "hint"; msg.textContent = "Prüfe Key bei TMDB…";
          const t = await api("/settings/tmdb-test", {method: "POST", body: {api_key: key}}).catch(e => ({ok: false, error: e.message}));
          next.disabled = false;
          if (!t.ok) { msg.className = "bad"; msg.textContent = t.error || "Key ungültig"; return; }
          await api("/settings", {method: "POST", body: {tmdb_api_key: key}});
        }
        st.step = 2; render();
      };
    } else if (st.step === 2) {
      const libs = await api("/libraries");
      c.innerHTML = `<h3 class="wh">Organisiere deine Medien</h3>
        <p class="wtext">Laterna organisiert deine Medien in Mediatheken. Du kannst beliebig viele Mediatheken hinzufügen, z. B. auch mehrere Mediatheken des gleichen Typs.</p>
        <div class="wlibs">${libs.map(l => `<div class="wlib"><span class="wlibico">${ICON[l.icon] || ICON[l.type]}</span><div class="wlibtext"><b>${esc(l.name)}</b><span>${LIB_TYPES[l.type]} · ${l.folders.map(esc).join(", ")}</span></div>
          <button data-edit="${l.id}" title="Bearbeiten">${ICON.pencil}</button><button data-del="${l.id}" title="Entfernen">✕</button></div>`).join("")}</div>
        <p style="text-align:center"><button id="waddlib" class="wsecondary">Mediathek hinzufügen</button></p>`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">Weiter</button>`;
      $("#waddlib", c).onclick = () => libraryDialog(null, {onSaved: render});
      c.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => libraryDialog(libs.find(l => l.id === +b.dataset.edit), {onSaved: render}));
      c.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (await uiConfirm("Mediathek entfernen? Die Dateien bleiben erhalten.")) { await api(`/libraries/${b.dataset.del}`, {method: "DELETE"}); render(); } });
      $("#wback", f).onclick = () => { st.step = 1; render(); };
      $("#wnext", f).onclick = () => { st.step = 3; render(); };
    } else if (st.step >= 3 && st.step <= 5) {
      // Abschnitte aus den Einstellungen direkt im Assistenten (settings.js); ungespeicherte Änderungen speichert „Weiter“ mit
      const [key, head, text] = [
        ["dienste", "Sonarr, Radarr & Co.", "Verwaltest du deine Medien mit Sonarr, Radarr, Lidarr oder ähnlichen Programmen? Dann trag sie hier ein: Laterna zeigt damit z. B. bald erscheinende Folgen und Filme. Du kannst diesen Schritt auch überspringen."],
        ["transcoder", "Transcoder", "Kann ein Gerät eine Datei nicht direkt abspielen, wandelt Laterna sie beim Abspielen um. Ein Grafikchip entlastet dabei den Prozessor. „Automatisch“ passt meistens."],
        ["email", "E-Mail", "Laterna verschickt Einladungen und Mails zum Zurücksetzen des Passworts. Ohne E-Mail-Einstellungen bekommst du die Zugangsdaten neuer Benutzer stattdessen angezeigt."],
      ][st.step - 3];
      c.innerHTML = `<h3 class="wh">${head}</h3><p class="wtext">${text}</p><div class="settings wsettings"></div>`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">Weiter</button>`;
      const box = $(".wsettings", c);
      try { await window.LaternaSections[key](box); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
      const step = st.step;
      $("#wback", f).onclick = () => { st.step = step - 1; render(); };
      $("#wnext", f).onclick = async () => {
        const open = [...box.querySelectorAll(".fsavebtn:not([disabled])")];
        open.forEach(b => b.click());
        if (open.length) await new Promise(r => setTimeout(r, 800));
        const err = box.querySelector(".fmsg.bad");
        if (err && err.textContent) { err.scrollIntoView({block: "center"}); return; }
        st.step = step + 1; render();
      };
    } else if (st.step === 6) {
      // Aussehen: start screen, screensaver and changing pictures - the sections of the settings, each with its preview
      const parts = [["startbildschirm", "Startbildschirm"], ["bildschirmschoner", "Bildschirmschoner"], ["wechselbilder", "Wechselnde Bilder"]];
      c.innerHTML = `<h3 class="wh">Aussehen</h3>
        <p class="wtext">Was beim Öffnen von Laterna erscheint, was bei längerer Pause den Bildschirm füllt und ob Filme und Serien alle paar Tage ein anderes Bild zeigen. Das gilt für alle Geräte – Browser, Apps und Fernseher – und lässt sich später jederzeit ändern.</p>
        ${parts.map(([k, t]) => `<h3 class="wh wsub">${t}</h3><div class="settings wsettings" data-k="${k}"></div>`).join("")}`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">Weiter</button>`;
      for (const [k] of parts) {
        const box = c.querySelector(`.wsettings[data-k="${k}"]`);
        try { await window.LaternaSections[k](box); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; }
      }
      $("#wback", f).onclick = () => { st.step = 5; render(); };
      $("#wnext", f).onclick = async () => {
        const open = [...c.querySelectorAll(".fsavebtn:not([disabled])")];
        open.forEach(b => b.click());
        if (open.length) await new Promise(r => setTimeout(r, 800));
        const err = c.querySelector(".fmsg.bad");
        if (err && err.textContent) { err.scrollIntoView({block: "center"}); return; }
        st.step = 7; render();
      };
    } else if (st.step === 7) {
      c.innerHTML = `<h3 class="wh">Sender, Studios &amp; Genre</h3>
        <p class="wtext">Auf der Startseite zeigt Laterna Reihen mit Sendern, Studios und Genres. Wähle aus, welche Reihen und Kacheln du sehen möchtest. Die Liste füllt sich, sobald der Scan die Infos von TMDB geholt hat.</p>
        <div id="wscan"></div><div class="settings wsettings"></div>`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">Weiter</button>`;
      const box = $(".wsettings", c);
      const show = async () => { try { await window.LaternaSections.senderstudios(box); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; } };
      await show();
      scanProgress($("#wscan", c), show);  // nach dem Scan die Liste mit allen neuen Sendern, Studios und Genres neu zeigen
      $("#wback", f).onclick = () => { st.step = 6; render(); };
      $("#wnext", f).onclick = () => { st.step = 8; render(); };
    } else {
      c.innerHTML = `<div class="wdone">${DEVICES_SVG}<button class="wsecondary" id="winstall">Laterna als App installieren</button></div>
        <p class="wtext">Fast fertig! Dein Laterna-Server ist gerade eifrig dabei, deine Mediendateien zu durchschauen, um sie bestmöglich präsentieren zu können. Öffne Laterna auf deinen Lieblingsgeräten im Browser oder installiere es als App und streame überall!</p>
        <div id="wscan"></div><div id="winstallhelp" class="wtext muted" hidden></div>`;
      f.innerHTML = `<button id="wback">Zurück</button><button class="primary" id="wnext">Fertig</button>`;
      $("#winstall", c).onclick = async () => {
        if (installEvt) { installEvt.prompt(); return; }
        const help = $("#winstallhelp", c); help.hidden = false;
        help.innerHTML = location.protocol !== "https:" && !["localhost", "127.0.0.1"].includes(location.hostname)
          ? "Browser bieten die Installation nur über HTTPS an. Öffne Laterna über deine öffentliche HTTPS-Adresse, oder lege auf Handy und Tablet über das Teilen-Menü ein Lesezeichen auf dem Startbildschirm an."
          : "Chrome/Edge: Symbol „App installieren“ rechts in der Adressleiste. iPhone/iPad (Safari): Teilen › „Zum Home-Bildschirm“. Android: Menü › „App installieren“.";
      };
      scanProgress($("#wscan", c));
      $("#wback", f).onclick = () => { st.step = 7; render(); };
      $("#wnext", f).onclick = () => wizardSummary(() => finish());
    }
  };
  render();
}

// ---------------------------------------------------------------- per-user web setup (sidebar)

async function webSetup(app) {
  const libs = await api("/libraries");
  const hidden = new Set(LATERNA.prefs.hidden_nav || []);
  const entries = [["watchlist", "Merkliste", ICON.bookmark], ...libs.map(l => ["lib:" + l.id, l.name, ICON[l.icon] || ICON[l.type]])];
  app.innerHTML = `<div class="websetup"><div class="wsleft">
      <label class="wsrow head"><span>Angeheftete Medienquellen</span><input type="checkbox" id="wsall"></label>
      ${entries.map(([k, label, ico]) => `<label class="wsrow"><span class="wsico">${ico}</span><b>${esc(label)}</b><input type="checkbox" data-k="${esc(k)}" ${hidden.has(k) ? "" : "checked"}></label>`).join("")}
    </div><div class="wsright"><div class="kicker">${esc(LATERNA.server)} Web-Einrichtung</div><h2>Medien individualisieren</h2>
      <p>Wähle die Elemente aus, die in deiner seitlichen Navigationsleiste erscheinen sollen. (Dies kann später jederzeit einfach geändert und ergänzt werden.)</p>
      <button class="primary wsdone" id="wsdone">Einrichtung abschließen</button></div></div>`;
  const boxes = [...app.querySelectorAll("[data-k]")], all = $("#wsall");
  const sync = () => { const n = boxes.filter(b => b.checked).length; all.checked = n === boxes.length; all.indeterminate = n > 0 && n < boxes.length; };
  boxes.forEach(b => b.onchange = sync); all.onchange = () => { boxes.forEach(b => b.checked = all.checked); sync(); }; sync();
  const done = async () => {
    await api("/me/prefs", {method: "PUT", body: {web_setup_done: true, hidden_nav: boxes.filter(b => !b.checked).map(b => b.dataset.k)}});
    location.href = "/";
  };
  $("#wsdone").onclick = done; $("#wizclose").onclick = done;
}

// ---------------------------------------------------------------- "share your watch history" prompt

function historyPrompt(hero) {
  const pick = (hero || []).find(h => h.backdrop_url || h.poster_url) || (hero || [])[0];
  const me = (LATERNA.user.username || "").split("@")[0];
  const m = document.createElement("div"); m.className = "modal histmodal";
  m.innerHTML = `<div class="hbox"><button class="hx" title="Schließen">✕</button>
    <h2>Teile deinen Abspielverlauf</h2>
    <p>Haben die anderen auf diesem Server den selben Geschmack wie du in puncto Filme und Serien? Teilt euren Abspielverlauf und findet es heraus!</p>
    <div class="hsel"><span>Mein Abspielverlauf</span><select id="hvis"><option value="users">👥 Alle Benutzer dieses Servers</option><option value="private">🔒 Privat</option></select></div>
    <div class="hdemo">
      ${pick ? `<div class="hposter" style="background-image:url('${pick.poster_url || pick.thumb_url}')"></div>` : ""}
      <div class="hcard c1"><span class="avatar">${esc(me.slice(0, 1).toUpperCase())}</span><div><b>${esc(me)}</b> hat gesehen<br><small>${pick ? esc(pick.title) : "Ein Film"}</small></div><i>✓</i></div>
      <div class="hcard c2"><div>Auf der Detailseite steht dann<br><b>„Gesehen von ${esc(me)}“</b></div></div>
    </div>
    <div class="hfoot"><p>Deine Einstellung gilt, bis du sie änderst. Du kannst sie jederzeit unter Einstellungen › Konto widerrufen. Geteilt wird nur, was du gesehen hast, nicht deine Suche oder Merkliste.</p><button class="primary" id="hok">Akzeptieren</button></div></div>`;
  document.body.appendChild(m);
  const save = async vis => { try { await api("/me/prefs", {method: "PUT", body: {history_visibility: vis, history_prompt_done: true}}); LATERNA.prefs.history_prompt_done = true; LATERNA.prefs.history_visibility = vis; } catch {} m.remove(); };
  $("#hok", m).onclick = () => save($("#hvis", m).value);
  $(".hx", m).onclick = () => save("private");
}

// ---------------------------------------------------------------- music

function fmtClock(s) { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); }
const trackEntry = (t, album, artist) => ({id: t.id, title: t.title, duration: t.duration, direct: t.direct_audio !== false,
  album: album ? album.title : "", albumId: album ? album.id : t.parent_id, artist: artist ? artist.title : "", cover: album ? `/api/items/${album.id}/image/${album.has_poster ? "poster" : "thumb"}` : null,
  book: !!(album && album.library && album.library.audiobook), chapters: t.chapters || []});

// audiobooks: where to continue = the part in progress, else the first one not finished yet (all finished: from the start)
function bookResume(tracks) {
  const i = tracks.findIndex(t => t.progress && !t.progress.watched && t.progress.position > 0);
  if (i >= 0) return {index: i, time: tracks[i].progress.position};
  const j = tracks.findIndex(t => !(t.progress && t.progress.watched));
  return {index: j >= 0 ? j : 0, time: 0};
}

async function musicPage(app, it) {
  musicCtx = true;
  const book = !!(it.library && it.library.audiobook);
  if (it.type === "artist") {
    const albums = it.children || [];
    const cover = it.has_poster ? it.poster_url : it.thumb_url;
    app.innerHTML = `<div class="mhero"><div class="mcover round">${cover ? `<img src="${cover}" alt="" onerror="this.remove()">` : ""}<span>${typeIcon("artist")}</span></div>
      <div class="mmeta"><div class="kicker">${book ? "Autor" : "Künstler"}</div><h1>${esc(it.title)}</h1><p class="muted">${albums.length} ${book ? (albums.length === 1 ? "Hörbuch" : "Hörbücher") : albums.length === 1 ? "Album" : "Alben"}</p>
      ${missingBlock(it.incomplete_detail)}
      ${book ? "" : `<div class="row"><button class="primary" id="playall">${ICON.play} Alle abspielen</button><button id="shuffle">🔀 Zufällig</button></div>`}</div></div>
      <h2>${book ? "Hörbücher" : "Alben"}</h2><div class="grid">${albums.map(a => card(a)).join("")}</div>`;
    if (book) return;
    const loadAll = async () => {
      const out = [];
      for (const a of albums) { const full = await api(`/items/${a.id}`); out.push(...full.children.filter(c => c.type === "track").map(t => trackEntry(t, full, it))); }
      return out;
    };
    $("#playall").onclick = async () => AudioPlayer.play(await loadAll(), 0);
    $("#shuffle").onclick = async () => { const q = await loadAll(); q.sort(() => Math.random() - .5); AudioPlayer.play(q, 0); };
    return;
  }
  const tracks = (it.children || []).filter(c => c.type === "track");
  const artist = it.parent;
  const total = tracks.reduce((a, t) => a + (t.duration || 0), 0);
  const discs = new Set(tracks.map(t => t.season_number || 1));
  const cover = it.has_poster ? it.poster_url : it.thumb_url;
  const queue = tracks.map(t => trackEntry(t, it, artist));
  const resume = book ? bookResume(tracks) : null;
  const allHeard = book && tracks.length > 0 && tracks.every(t => t.progress && t.progress.watched);
  const resumeLabel = resume && (resume.time > 0 || resume.index > 0)
    ? `Weiterhören <small>(${tracks.length > 1 ? `Teil ${resume.index + 1} · ` : ""}${fmtClock(resume.time)})</small>` : "Abspielen";
  // a single file with chapter marks (m4b): list the chapters instead of the one track
  const chapterView = book && tracks.length === 1 && (tracks[0].chapters || []).length > 1;
  let lastDisc = null;
  const trackRow = (t, i) => {
    const d = t.season_number || 1; const head = discs.size > 1 && d !== lastDisc ? `<div class="disc">CD ${d}</div>` : ""; lastDisc = d;
    const p = t.progress, pct = book && p && !p.watched && t.duration ? Math.min(100, p.position / t.duration * 100) : 0;
    const state = book && p && p.watched ? `<span class="tdone" title="Gehört">✓</span>` : pct ? `<span class="tbar"><i style="width:${pct}%"></i></span>` : "";
    const mark = book ? `<button class="tmark iconbtn ${p && p.watched ? "on" : ""}" data-id="${t.id}" data-v="${p && p.watched ? 0 : 1}" title="${p && p.watched ? "Als ungehört markieren" : "Als gehört markieren"}">${ICON.check}</button>` : "";
    return `${head}<div class="track" data-i="${i}" data-id="${t.id}"><span class="tnum">${t.episode_number || i + 1}</span><span class="tplay">${ICON.play}</span><span class="ttitle">${esc(t.title)}</span>${state}<span class="tdur">${fmtClock(t.duration)}</span>${mark}</div>`;
  };
  const chapterRows = () => {
    const t = tracks[0], ch = t.chapters, at = t.progress && !t.progress.watched ? t.progress.position : -1;
    return ch.map((c, k) => {
      const end = k + 1 < ch.length ? ch[k + 1].start : t.duration || c.start;
      const state = t.progress && t.progress.watched || at >= end ? `<span class="tdone" title="Gehört">✓</span>` : at >= c.start ? `<span class="tbar"><i style="width:${Math.min(100, (at - c.start) / Math.max(1, end - c.start) * 100)}%"></i></span>` : "";
      return `<div class="track chapter" data-start="${c.start}"><span class="tnum">${k + 1}</span><span class="tplay">${ICON.play}</span><span class="ttitle">${esc(c.title || "Kapitel " + (k + 1))}</span>${state}<span class="tdur">${fmtClock(end - c.start)}</span></div>`;
    }).join("");
  };
  app.innerHTML = `<div class="mhero"><div class="mcover">${cover ? `<img src="${cover}" alt="" onerror="this.remove()">` : ""}<span>${typeIcon("album")}</span></div>
    <div class="mmeta"><div class="kicker">${book ? "Hörbuch" : "Album"}</div><h1>${esc(it.title)}</h1>
    <p>${artist ? `${book ? "von " : ""}<a href="/item/${artist.id}" class="mlink">${esc(artist.title)}</a>` : ""}${it.year ? " · " + it.year : ""}${it.genres ? " · " + esc(it.genres) : ""}</p>
    ${missingBlock(it.incomplete_detail)}
    <p class="muted">${chapterView ? tracks[0].chapters.length + " Kapitel" : tracks.length + (book ? (tracks.length === 1 ? " Teil" : " Teile") : " Titel")} · ${fmtDur(total)}</p>
    <div class="row"><button class="primary" id="playall">${ICON.play} ${book ? resumeLabel : "Abspielen"}</button>${book ? (resumeLabel !== "Abspielen" ? `<button id="fromstart">⟲ Von vorne</button>` : "") : `<button id="shuffle">🔀 Zufällig</button>`}${book ? `<button id="bookmark" data-v="${allHeard ? 0 : 1}">${ICON.check} ${allHeard ? "Als ungehört markieren" : "Als gehört markieren"}</button>` : ""}</div></div></div>
    <div class="tracks">${chapterView ? chapterRows() : tracks.map(trackRow).join("")}</div>`;
  if (chapterView) app.querySelectorAll(".track.chapter").forEach(el => el.onclick = () => AudioPlayer.play(queue, 0, +el.dataset.start));
  else app.querySelectorAll(".track").forEach(el => el.onclick = e => {
    if (e.target.closest(".tmark")) return;
    const i = +el.dataset.i, p = tracks[i].progress;
    AudioPlayer.play(queue, i, book && p && !p.watched ? p.position : 0);
  });
  $("#playall").onclick = () => book ? AudioPlayer.play(queue, resume.index, resume.time) : AudioPlayer.play(queue, 0);
  if ($("#fromstart")) $("#fromstart").onclick = () => AudioPlayer.play(queue, 0, 0);
  // gehoert / ungehoert markieren: ganzes Hoerbuch (alle Teile) oder ein Teil; danach die Seite neu aufbauen
  const remark = async (id, v) => { await api(`/items/${id}/watched?value=${v === "1"}`, {method: "POST"}); watchedChanged(); musicPage(app, await api(`/items/${it.id}`)); };
  if ($("#bookmark")) $("#bookmark").onclick = () => remark(it.id, $("#bookmark").dataset.v);
  app.querySelectorAll(".tmark").forEach(b => b.onclick = e => { e.stopPropagation(); remark(b.dataset.id, b.dataset.v); });
  if ($("#shuffle")) $("#shuffle").onclick = () => AudioPlayer.play([...queue].sort(() => Math.random() - .5), 0);
  AudioPlayer.highlight();
}

// Global audio player bar; the queue survives page changes (sessionStorage) and resumes where it was.
// Audiobooks (library option) get chapters, speed, sleep timer, 15 s back / 10 s forward and server-side progress.
const AudioPlayer = (() => {
  const KEY = "laterna.audio";
  const RATES = [0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
  let st = null, el = null, bar = null, offset = 0, saveTimer = null, ticks = 0;
  let sleep = null;   // {mode: "min", until} | {mode: "chapter", chap, track} | {mode: "track", track}
  const cur = () => st && st.queue[st.index];
  const pos = () => offset + (el ? el.currentTime || 0 : 0);
  const isBook = () => !!(cur() && cur().book);
  const rate = () => +localStorage.getItem("laterna.bookRate") || 1;
  const persist = () => { if (st) sessionStorage.setItem(KEY, JSON.stringify({...st, time: pos(), playing: el && !el.paused})); };
  const src = (t, start = 0) => `/api/items/${t.id}/audio${start > 0 ? "?start=" + start.toFixed(1) : ""}`;
  const q = s => bar.querySelector(s);
  // chapters of the current file (m4b); a chapter ends where the next one starts
  const chaps = () => (isBook() && cur().chapters) || [];
  const chapAt = (t = pos()) => { const c = chaps(); let i = -1; for (let k = 0; k < c.length; k++) if (c[k].start <= t + 0.5) i = k; return i; };
  const chapEnd = i => { const c = chaps(); return i + 1 < c.length ? c[i + 1].start : dur(); };
  function report(watched = false) {
    const t = cur(); if (!t || !t.book || !el) return;
    const body = {position: watched ? dur() : pos(), duration: dur(), watched};
    fetch(`/api/items/${t.id}/progress`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), keepalive: true}).catch(() => {});
  }
  function ensure() {
    if (bar) return;
    el = document.createElement("audio"); el.preload = "auto";
    bar = document.createElement("div"); bar.className = "abar";
    bar.innerHTML = `<a class="acover" href="#"><img alt=""></a><div class="ainfo"><b class="atitle"></b><span class="asub"></span></div>
      <div class="actrl"><button class="aprev" title="Zurück">⏮</button><button class="aback" title="15 Sekunden zurück" hidden>↺15</button><button class="aplay" title="Play/Pause">▶</button><button class="afwd" title="10 Sekunden vor" hidden>10↻</button><button class="anext" title="Weiter">⏭</button></div>
      <div class="aseek"><span class="acur">0:00</span><input type="range" min="0" max="1000" value="0" class="arange"><span class="adur">0:00</span></div>
      <div class="abook" hidden><button class="achap" title="Kapitel">☰</button>
        <select class="arate" title="Abspieltempo">${[...RATES].reverse().map(r => `<option value="${r}">${String(r).replace(".", ",")}×</option>`).join("")}</select>
        <select class="asleep" title="Sleep-Timer"><option value="">💤 Aus</option><option value="15">15 Min.</option><option value="30">30 Min.</option><option value="45">45 Min.</option><option value="60">60 Min.</option><option value="90">90 Min.</option><option value="chapter">Kapitelende</option><option value="track">Ende des Teils</option></select>
        <span class="asleepinfo"></span></div>
      <div class="achaplist" hidden></div>
      <input type="range" min="0" max="100" class="avol" title="Lautstärke"><button class="aclose" title="Schließen">✕</button>`;
    document.body.appendChild(bar); document.body.appendChild(el); document.body.classList.add("hasabar");
    q(".aplay").onclick = () => el.paused ? el.play().catch(() => {}) : el.pause();
    q(".aprev").onclick = prev;
    q(".anext").onclick = next;
    q(".aback").onclick = () => seek(Math.max(0, pos() - 15));
    q(".afwd").onclick = () => seek(Math.min(dur() || pos() + 10, pos() + 10));
    q(".aclose").onclick = stop;
    const vol = q(".avol"); vol.value = Math.round((+localStorage.getItem("laterna.volume") || 0.8) * 100);
    el.volume = vol.value / 100; vol.oninput = () => { el.volume = vol.value / 100; localStorage.setItem("laterna.volume", el.volume); };
    const range = q(".arange"); let dragging = false;
    range.oninput = () => { dragging = true; q(".acur").textContent = fmtClock(range.value / 1000 * dur()); };
    range.onchange = () => { dragging = false; seek(range.value / 1000 * dur()); };
    el.ontimeupdate = () => {
      if (!dragging && dur()) range.value = Math.round(pos() / dur() * 1000);
      q(".acur").textContent = fmtClock(pos());
      if (isBook()) { showSub(); checkSleep(); }
    };
    el.onplay = el.onpause = () => { q(".aplay").textContent = el.paused ? "▶" : "⏸"; if (el.paused) report(); persist(); highlight(); };
    el.onended = () => {
      if (isBook()) report(true);
      if (sleep && (sleep.mode === "track" || sleep.mode === "chapter")) { clearSleep(); persist(); return; }   // stop after this part
      go(st.index + 1, true);
    };
    el.onerror = () => { q(".asub").textContent = "Wiedergabe fehlgeschlagen"; };
    const sel = q(".arate");
    sel.onchange = () => { localStorage.setItem("laterna.bookRate", sel.value); applyRate(); };
    q(".asleep").onchange = e => setSleep(e.target.value);
    q(".achap").onclick = e => { e.stopPropagation(); toggleChapters(); };
    document.addEventListener("click", e => { if (bar && !q(".achaplist").hidden && !e.target.closest(".achaplist")) q(".achaplist").hidden = true; });
    saveTimer = setInterval(() => { persist(); if (isBook() && !el.paused && ++ticks % 2 === 0) report(); if (sleep) showSleep(); }, 5000);
    window.addEventListener("beforeunload", () => { persist(); if (isBook() && !el.paused) report(); });
    if ("mediaSession" in navigator) {
      navigator.mediaSession.setActionHandler("previoustrack", prev);
      navigator.mediaSession.setActionHandler("nexttrack", next);
      try {
        navigator.mediaSession.setActionHandler("seekbackward", () => seek(Math.max(0, pos() - 15)));
        navigator.mediaSession.setActionHandler("seekforward", () => seek(pos() + 10));
      } catch {}
    }
  }
  const dur = () => (cur() && cur().duration) || (el && isFinite(el.duration) ? el.duration : 0);
  function applyRate() { const r = isBook() ? rate() : 1; el.defaultPlaybackRate = r; el.playbackRate = r; }
  function seek(t) {
    const tr = cur(); if (!tr) return;
    if (tr.direct) { el.currentTime = t; return; }
    offset = t; const playing = !el.paused; el.src = src(tr, t); applyRate(); if (playing) el.play().catch(() => {});   // transcoded: restart at position
  }
  // ⏮ / ⏭: with chapters they move between chapters (and on to the previous/next part at the edges)
  function prev() {
    const c = chaps();
    if (c.length > 1) {
      const i = chapAt();
      if (i >= 0 && pos() - c[i].start > 4) return seek(c[i].start);
      if (i > 0) return seek(c[i - 1].start);
    }
    if (pos() > 4) return seek(0);
    go(st.index - 1);
  }
  function next() {
    const c = chaps(), i = chapAt();
    if (c.length > 1 && i + 1 < c.length) return seek(c[i + 1].start);
    if (isBook()) report(true);
    go(st.index + 1);
  }
  function showSub() {
    const t = cur(), c = chaps(), i = chapAt();
    const part = isBook() && st.queue.length > 1 ? `Teil ${st.index + 1}/${st.queue.length}` : "";
    const chap = c.length > 1 && i >= 0 ? `Kapitel ${i + 1}/${c.length}${c[i].title ? ": " + c[i].title : ""}` : "";
    const text = isBook() ? [t.artist, part, chap].filter(Boolean).join(" · ") : [t.artist, t.album].filter(Boolean).join(" · ");
    if (q(".asub").textContent !== text) q(".asub").textContent = text;
  }
  function toggleChapters() {
    const list = q(".achaplist"), c = chaps();
    if (!list.hidden) { list.hidden = true; return; }
    const i = chapAt();
    const rows = c.length > 1 ? c.map((x, k) => `<button data-k="${k}" class="${k === i ? "on" : ""}"><span>${k + 1}</span><b>${esc(x.title || "Kapitel " + (k + 1))}</b><small>${fmtClock(x.start)}</small></button>`)
      : st.queue.map((x, k) => `<button data-p="${k}" class="${k === st.index ? "on" : ""}"><span>${k + 1}</span><b>${esc(x.title)}</b><small>${fmtClock(x.duration)}</small></button>`);
    list.innerHTML = `<div class="achead">${c.length > 1 ? "Kapitel" : "Teile"}</div>${rows.join("")}`;
    list.querySelectorAll("[data-k]").forEach(b => b.onclick = () => { seek(c[+b.dataset.k].start); list.hidden = true; });
    list.querySelectorAll("[data-p]").forEach(b => b.onclick = () => { report(); go(+b.dataset.p); list.hidden = true; });
    list.hidden = false;
    const on = list.querySelector(".on"); if (on) on.scrollIntoView({block: "center"});
  }
  // sleep timer: after N minutes, at the end of the chapter or at the end of the part
  function setSleep(v) {
    if (!v) return clearSleep();
    if (v === "chapter" && chaps().length > 1) sleep = {mode: "chapter", chap: chapAt(), track: st.index};
    else if (v === "chapter" || v === "track") sleep = {mode: "track", track: st.index};
    else sleep = {mode: "min", until: Date.now() + +v * 60000};
    showSleep();
  }
  function clearSleep() { sleep = null; if (bar) { q(".asleep").value = ""; q(".asleepinfo").textContent = ""; } }
  function showSleep() {
    if (!sleep) return;
    q(".asleepinfo").textContent = sleep.mode === "min" ? Math.max(0, Math.ceil((sleep.until - Date.now()) / 60000)) + " Min." : "";
    checkSleep();
  }
  function checkSleep() {
    if (!sleep || el.paused) return;
    const stopNow = sleep.mode === "min" ? Date.now() >= sleep.until
      : sleep.mode === "chapter" ? st.index !== sleep.track || chapAt() > sleep.chap : st.index !== sleep.track;
    if (!stopNow) return;
    if (sleep.mode === "chapter" && st.index === sleep.track) { const s = chaps()[chapAt()]; if (s) seek(s.start); }   // continue later at the start of the next chapter
    el.pause(); clearSleep();
  }
  function load(start = 0, autoplay = true) {
    const t = cur(); if (!t) return stop();
    ensure();
    offset = t.direct ? 0 : start;
    el.src = src(t, t.direct ? 0 : start);
    applyRate();
    if (t.direct && start > 0) el.addEventListener("loadedmetadata", () => { el.currentTime = start; }, {once: true});
    q(".atitle").textContent = isBook() ? t.album || t.title : t.title;
    showSub();
    q(".adur").textContent = fmtClock(t.duration); q(".acover").href = `/item/${t.albumId}`;
    q(".abook").hidden = q(".aback").hidden = q(".afwd").hidden = !isBook();
    q(".arate").value = String(rate());
    q(".achap").hidden = !(chaps().length > 1 || st.queue.length > 1);
    q(".achaplist").hidden = true;
    const img = q(".acover img"); img.style.visibility = ""; img.src = t.cover || ""; img.onerror = () => img.style.visibility = "hidden";
    if ("mediaSession" in navigator) navigator.mediaSession.metadata = new MediaMetadata({title: isBook() ? t.album || t.title : t.title, artist: t.artist, album: isBook() ? t.title : t.album, artwork: t.cover ? [{src: t.cover}] : []});
    if (autoplay) el.play().catch(() => { q(".aplay").textContent = "▶"; });
    persist(); highlight();
  }
  function go(i, auto = false) {
    if (!st) return;
    if (i < 0) i = 0;
    if (i >= st.queue.length) { if (auto) { el.pause(); persist(); } return; }
    st.index = i; load(0);
  }
  function stop() {
    if (el && isBook() && !el.paused) report();
    if (el) { el.pause(); el.remove(); } if (bar) bar.remove(); clearInterval(saveTimer);
    el = bar = null; st = null; sleep = null; sessionStorage.removeItem(KEY); document.body.classList.remove("hasabar"); highlight();
  }
  function highlight() {
    document.querySelectorAll(".track").forEach(r => r.classList.toggle("playing", !!(st && cur() && +r.dataset.id === cur().id)));
  }
  function play(queue, index, start = 0) {
    if (!queue.length) return;
    if (el && isBook() && !el.paused) report();   // keep the position of what was playing before
    st = {queue, index}; load(start || 0);
  }
  function restore() {
    try {
      const s = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (!s || !s.queue || !s.queue.length) return;
      st = {queue: s.queue, index: s.index}; load(s.time || 0, !!s.playing);
    } catch {}
  }
  return {play, restore, highlight, stop, active: () => !!st};
})();

// Musik-Mediathek: solange man darin bleibt, wechseln die Seiten ohne Neuladen, die Musik spielt durch.
// Wer sie verlässt (Startseite, andere Mediathek, Einstellungen …), beendet die Musik, die Leiste verschwindet.
let musicCtx = false;   // die angezeigte Seite gehört zur Musik (Mediathek, Künstler, Album); setzen pages.library / musicPage

async function renderPage(keepScroll = false) {
  const app = $("#app"), y = window.scrollY;
  musicCtx = false;
  try { const sp = window.SKIN && SKIN.page(LATERNA.page); if (!(sp && await sp(app))) await pages[LATERNA.page](app); } catch (e) { app.innerHTML = `<p class="error">Fehler: ${esc(e.message)}</p>`; console.error(e); }
  if (keepScroll) window.scrollTo(0, y);
  if (window.top !== window) return;
  if (musicCtx) {
    if (!AudioPlayer.active()) AudioPlayer.restore();
    if (!(history.state && history.state.laternaMusic)) history.replaceState({...(history.state || {}), laternaMusic: true}, "");
  } else AudioPlayer.stop();
}

// Ziel innerhalb der Musik? Dann ohne Neuladen anzeigen, sonst normal hinnavigieren
async function musicGo(url, push = true) {
  const u = new URL(url, location.href), m = u.pathname.match(/^\/(library|item)\/(\d+)$/);
  const leave = () => { location.href = u.pathname + u.search; };
  if (!m) return leave();
  try {
    if (m[1] === "library") { const lib = (await api("/libraries")).find(l => l.id === +m[2]); if (!lib || lib.type !== "music") return leave(); }
    else { const it = await api(`/items/${m[2]}`); if (it.type !== "album" && it.type !== "artist") return leave(); }
  } catch (e) { return leave(); }
  if (push) history.pushState({laternaMusic: true}, "", u.pathname + u.search);
  LATERNA.page = m[1]; LATERNA.pageId = +m[2];
  window.scrollTo(0, 0);
  await renderPage();
}

document.addEventListener("click", e => {
  if (!musicCtx || window.top !== window || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
  const u = new URL(a.href, location.href);
  if (u.origin !== location.origin || !/^\/(library|item)\/\d+$/.test(u.pathname)) return;
  e.preventDefault(); musicGo(u.pathname + u.search);
});
// Zurück/Vor zwischen Musikseiten (der Player-Rahmen hat seinen eigenen Handler weiter unten)
window.addEventListener("popstate", e => {
  if (document.querySelector(".playerframe")) return;
  if (e.state && e.state.laternaMusic) musicGo(location.pathname + location.search, false);
});

// ---------------------------------------------------------------- photos & folders

async function folderPage(app, it) {
  const children = it.children || [];
  const crumbs = [it.library ? `<a href="/library/${it.library.id}">${esc(it.library.name)}</a>` : "", it.parent ? `<a href="/item/${it.parent.id}">${esc(it.parent.title)}</a>` : ""].filter(Boolean);
  const photos = children.filter(c => c.type === "photo");
  app.innerHTML = `<div class="toolbar"><div><div class="muted">${crumbs.join(" › ")}</div><h1>${esc(it.title)}</h1></div><span class="muted">${children.length} Einträge</span>
    <span style="flex:1"></span>${photos.length ? `<button id="slideshow">▶ Diashow</button>` : ""}</div>
    ${children.length ? `<div class="grid ${it.library && it.library.type === "other" ? "widegrid" : ""}">${children.map(c => card(c)).join("")}</div>` : "<div class='empty'><b>📁</b>Leer.</div>"}`;
  bindPhotos(app, children);
  const ss = $("#slideshow"); if (ss) ss.onclick = () => lightbox(photos, 0, null, true);
}

function bindPhotos(root, items) {
  const photos = (items || []).filter(i => i.type === "photo");
  root.querySelectorAll("a[data-photo]").forEach(a => a.onclick = e => {
    e.preventDefault();
    const list = photos.length ? photos : [{id: +a.dataset.photo, title: ""}];
    lightbox(list, Math.max(0, list.findIndex(p => p.id === +a.dataset.photo)));
  });
}

function lightbox(list, index, onClose, autoplay = false) {
  const m = document.createElement("div"); m.className = "lightbox";
  m.innerHTML = `<img class="lbimg" alt=""><div class="lbbar"><span class="lbtitle"></span><span class="lbcount"></span><span style="flex:1"></span>
    <button class="lbplay" title="Diashow">▶</button><a class="lbdl" title="Original herunterladen"><button>⬇</button></a><button class="lbx" title="Schließen (Esc)">✕</button></div>
    <button class="lbprev" title="Zurück (←)">‹</button><button class="lbnext" title="Weiter (→)">›</button>`;
  document.body.appendChild(m);
  const img = $(".lbimg", m); let timer = null;
  const show = i => {
    index = (i + list.length) % list.length; const p = list[index];
    img.src = `/api/items/${p.id}/file`; img.onerror = () => { img.onerror = null; img.src = `/api/items/${p.id}/image/thumb`; };
    $(".lbtitle", m).textContent = p.title || ""; $(".lbcount", m).textContent = list.length > 1 ? `${index + 1} / ${list.length}` : "";
    $(".lbdl", m).href = `/api/items/${p.id}/file?download=true`;
    if (list[index + 1]) new Image().src = `/api/items/${list[index + 1].id}/file`;   // preload next
  };
  const close = () => { clearInterval(timer); m.remove(); document.removeEventListener("keydown", key); if (onClose) onClose(); };
  const toggle = () => { if (timer) { clearInterval(timer); timer = null; } else timer = setInterval(() => show(index + 1), 4000); $(".lbplay", m).textContent = timer ? "⏸" : "▶"; };
  const key = e => { if (e.key === "Escape") close(); else if (e.key === "ArrowLeft") show(index - 1); else if (e.key === "ArrowRight") show(index + 1); else if (e.key === " ") { e.preventDefault(); toggle(); } };
  document.addEventListener("keydown", key);
  $(".lbx", m).onclick = close; $(".lbprev", m).onclick = () => show(index - 1); $(".lbnext", m).onclick = () => show(index + 1); $(".lbplay", m).onclick = toggle;
  img.onclick = () => show(index + 1);
  if (list.length < 2) { $(".lbprev", m).hidden = $(".lbnext", m).hidden = $(".lbplay", m).hidden = true; }
  show(index); if (autoplay) toggle();
}

// ---------------------------------------------------------------- shared helpers (0.6)

function avatarHtml(who, size = "") {
  const name = (who && (who.name || who.display_name || who.username)) || "?";
  return who && who.avatar_url ? `<span class="av ${size}"><img src="${who.avatar_url}" alt=""></span>`
    : `<span class="av ${size}" style="background:${avatarColor(name)}">${esc(name.slice(0, 1).toUpperCase())}</span>`;
}
// "Wer schaut gerade?": every profile picture sits as the glass of a lantern (ring, cap, frame, base - metal like the
// start screen's lamp); it lights up for the signed-in profile and on hover/focus
// "Wer schaut gerade?": every profile as the Laterna logo - handle, cap, metal frame, blue-violet glass with the picture
// inside, two-step base, light rays and glow (stronger for the signed-in profile and on hover/focus)
let LT_N = 0;
function lanternFor(u) {
  const n = ++LT_N, name = (u && (u.name || u.display_name || u.username)) || "?";
  const pic = u && u.add ? `<text x="32" y="41.6" text-anchor="middle" font-size="16" font-weight="300" fill="#f3efff">+</text>`
    : u && u.avatar_url ? `<image href="${esc(u.avatar_url)}" x="19.5" y="23.5" width="25" height="25" preserveAspectRatio="xMidYMid slice" clip-path="url(#ltc${n})"/>`
    : `<rect x="19.5" y="23.5" width="25" height="25" rx="1.5" fill="${avatarColor(name)}"/><text x="32" y="40.3" text-anchor="middle" font-size="13" font-weight="700" fill="#fff">${esc(name.slice(0, 1).toUpperCase())}</text>`;
  return `<span class="lantern"><svg viewBox="12 2 40 59" aria-hidden="true"><defs>
      <radialGradient id="ltg${n}" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#8ab4ff" stop-opacity=".55"/><stop offset=".6" stop-color="#6c5ce7" stop-opacity=".18"/><stop offset="1" stop-color="#6c5ce7" stop-opacity="0"/></radialGradient>
      <linearGradient id="lts${n}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>
      <linearGradient id="ltm${n}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#c9c9d1"/><stop offset="1" stop-color="#8d8d97"/></linearGradient>
      <linearGradient id="ltb${n}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6aa2ff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient>
      <clipPath id="ltc${n}"><rect x="19.5" y="23.5" width="25" height="25" rx="1.5"/></clipPath></defs>
    <circle class="ltglow" cx="32" cy="36" r="29" fill="url(#ltg${n})"/>
    <path d="M26 9a6 6 0 0 1 12 0" fill="none" stroke="url(#ltm${n})" stroke-width="2.4" stroke-linecap="round"/>
    <rect x="30" y="8.5" width="4" height="4.5" rx="1" fill="#c9c9d1"/>
    <path d="M18 13h28l-4 7H22z" fill="url(#ltm${n})"/>
    <rect x="16" y="20" width="32" height="31.5" rx="2.5" fill="#1b1b21" stroke="url(#ltm${n})" stroke-width="2.2"/>
    <rect x="19.5" y="23.5" width="25" height="25" rx="1.5" fill="url(#lts${n})"/>
    ${pic}
    <rect x="13" y="51.5" width="38" height="5" rx="1.8" fill="url(#ltm${n})"/>
    <rect x="18" y="56.5" width="28" height="3.5" rx="1" fill="#8d8d97"/>
    <g class="ltcol"><path d="M26 9a6 6 0 0 1 12 0" fill="none" stroke="url(#ltb${n})" stroke-width="2.4" stroke-linecap="round"/>
      <rect x="30" y="8.5" width="4" height="4.5" rx="1" fill="#8ab4ff"/><path d="M18 13h28l-4 7H22z" fill="url(#ltb${n})"/>
      <rect x="16" y="20" width="32" height="31.5" rx="2.5" fill="none" stroke="url(#ltb${n})" stroke-width="2.2"/>
      <rect x="13" y="51.5" width="38" height="5" rx="1.8" fill="url(#ltb${n})"/><rect x="18" y="56.5" width="28" height="3.5" rx="1" fill="#5b4fd0"/></g></svg></span>`;
}
// older app versions (offline picker) hand over avatar HTML
function lanternWrap(inner) {
  const m = /src="([^"]+)"/.exec(inner || ""), t = /<span[^>]*>([^<]*)<\/span>\s*$/.exec(inner || "");
  return lanternFor(/>\+</.test(inner || "") ? {add: true} : {avatar_url: m && m[1], name: t ? t[1] : "?"});
}
function avatarColor(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 45% 42%)`; }
function fmtAgo(ts) {
  const d = Date.now() / 1000 - ts;
  if (d < 90) return "gerade eben";
  if (d < 3600) return `vor ${Math.round(d / 60)} Min.`;
  if (d < 86400) { const h = Math.floor(d / 3600), m = Math.round((d % 3600) / 60); return `vor ${h} Std.${m ? " " + m + " Min." : ""}`; }
  if (d < 86400 * 30) { const dd = Math.floor(d / 86400), h = Math.round((d % 86400) / 3600); return `vor ${dd} ${dd === 1 ? "Tag" : "Tagen"}${h ? " " + h + " Std." : ""}`; }
  return fmtDay(ts);
}
function fmtDay(ts) { return ts ? new Date(ts * 1000).toLocaleDateString("de-AT") : "–"; }
function fmtTime(ts) { return ts ? new Date(ts * 1000).toLocaleTimeString("de-AT", {hour: "2-digit", minute: "2-digit", hour12: LATERNA.prefs.time_format === "12"}) : ""; }
function modal(html, cls = "") {
  const m = document.createElement("div"); m.className = "modal picker-modal " + cls;
  m.innerHTML = `<div class="box">${html}</div>`;
  document.body.appendChild(m);
  m.onclick = e => { if (e.target === m) m.remove(); };
  // phones: a tap on a button must not take the focus away from the input first (the keyboard would close, the page
  // would shift under the finger and the tap would be lost) - keep the focus, so the click itself goes through
  m.addEventListener("pointerdown", e => { if (e.target.closest("button, label.btnlike")) e.preventDefault(); });
  const key = e => { if (e.key === "Escape") { m.remove(); document.removeEventListener("keydown", key); } };
  document.addEventListener("keydown", key);
  return m;
}
// Laterna's own notice / question / input windows instead of the browser's (alert, confirm, prompt): same look as the
// rest, a real "Abbrechen", the text with its line breaks. All return a Promise (await them).
// The first paragraph is the headline; a question about deleting/removing gets a red button named after the action.
function uiDialog(text, {input = null, cancel = true, ok = null} = {}) {
  return new Promise(resolve => {
    const parts = String(text ?? "").split(/\n\s*\n/);
    const head = parts.shift(), rest = parts.join("\n\n");
    const danger = cancel && input === null && /lösch|entfern|zurücksetzen|abmelden|trennen|beenden|abbrechen und/i.test(head);
    const verb = (head.match(/\b(löschen|entfernen|zurücksetzen|abmelden|trennen|beenden|verschieben|übernehmen|wiederherstellen|neu starten|starten)\b/i) || [])[1];
    const okText = ok || (input !== null ? "OK" : cancel && verb ? verb[0].toUpperCase() + verb.slice(1) : "OK");
    const m = modal(`<div class="uidlg"><p class="uihead">${esc(head)}</p>${rest ? `<p class="uitext">${esc(rest)}</p>` : ""}
      ${input !== null ? `<input class="uiinput" value="${esc(input)}" autocomplete="off" spellcheck="false">` : ""}
      <div class="row uibtns">${cancel ? '<button class="uino">Abbrechen</button>' : ""}<button class="uiyes ${danger ? "danger" : "primary"}">${esc(okText)}</button></div></div>`, "uidlgm");
    const inp = m.querySelector(".uiinput");
    const done = v => { resolve(v); Element.prototype.remove.call(m); document.removeEventListener("keydown", key, true); };
    const yes = () => done(input !== null ? inp.value : true);
    const no = () => done(input !== null ? null : cancel ? false : undefined);
    const key = e => {
      if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); no(); }
      else if (e.key === "Enter" && (inp ? document.activeElement === inp : true)) { e.preventDefault(); yes(); }
    };
    document.addEventListener("keydown", key, true);  // before the windows below (an Escape closes only this one)
    m.remove = no;  // click next to it
    m.querySelector(".uiyes").onclick = yes;
    if (cancel) m.querySelector(".uino").onclick = no;
    setTimeout(() => (inp ? (inp.focus(), inp.select()) : m.querySelector(".uiyes").focus()), 0);
  });
}
const uiAlert = text => uiDialog(text, {cancel: false});
const uiConfirm = (text, opts) => uiDialog(text, opts);
const uiPrompt = (text, value = "") => uiDialog(text, {input: value ?? ""});

// Picture chosen in the picture dialog: as the new standard, or only for now? Resolves true / false, null = cancelled.
function askArtDefault(src, kind) {
  const what = kind === "poster" ? "Poster" : "Hintergrund";
  return new Promise(resolve => {
    const m = modal(`<h3 style="margin-top:0">${what} übernehmen</h3>
      <div class="adask"><img src="${esc(src)}" alt="" class="${kind}">
        <div class="adopts">
          <button class="primary adbtn" data-v="1"><b>Als Standard setzen</b><span>Ersetzt das bisherige Standardbild (z. B. von TMDB) und bleibt auch nach „Metadaten neu laden“.</span></button>
          <button class="adbtn" data-v="0"><b>Nur jetzt verwenden</b><span>Das Standardbild bleibt gemerkt – „Auf Standard zurücksetzen“ holt es zurück.</span></button>
        </div></div>
      <div class="row" style="justify-content:flex-end;margin-top:.8em"><button class="adcancel">Abbrechen</button></div>`, "adaskm");
    const done = v => { resolve(v); Element.prototype.remove.call(m); };
    m.remove = () => done(null);  // backdrop click, Escape
    m.querySelectorAll(".adbtn").forEach(b => b.onclick = () => done(b.dataset.v === "1"));
    m.querySelector(".adcancel").onclick = () => done(null);
    m.querySelector(".adbtn").focus();
  });
}
function stars(v, max = 5) {
  if (v == null) return "";
  let out = "";
  for (let i = 1; i <= max; i++) out += `<i class="st ${v >= i ? "full" : v >= i - 0.5 ? "half" : ""}">★</i>`;
  return `<span class="stars" title="${v} von ${max}">${out}</span>`;
}

// ---------------------------------------------------------------- live search (no Enter needed)

// X button inside a search field: empties it with one click (same look in every browser, the native one is hidden)
function addClearButton(input, onClear) {
  const wrap = document.createElement("span"); wrap.className = "sclearwrap";
  input.parentNode.insertBefore(wrap, input); wrap.appendChild(input);
  const b = document.createElement("button");
  b.type = "button"; b.className = "sclear"; b.title = "Suchfeld leeren"; b.setAttribute("aria-label", "Suchfeld leeren"); b.textContent = "✕";
  wrap.appendChild(b);
  const upd = () => { b.hidden = !input.value; };
  input.addEventListener("input", upd); upd();
  b.addEventListener("mousedown", e => e.preventDefault());  // keep the focus in the field
  b.addEventListener("click", () => { input.value = ""; upd(); onClear(); input.focus(); });
  return upd;
}

function initLiveSearch() {
  const form = $(".searchform"), input = form && form.querySelector("input");
  if (!input) return;
  input.setAttribute("autocomplete", "off");
  const box = document.createElement("div"); box.className = "livesearch"; box.hidden = true;
  form.style.position = "relative"; form.appendChild(box);
  let timer = null, seq = 0, sel = -1;
  const onSearchPage = LATERNA.page === "search";
  const filterCards = q => {  // library / watchlist / folder pages: hide non-matching tiles right away
    const cards = document.querySelectorAll("#app .grid .card");
    if (!cards.length) return 0;
    let shown = 0;
    cards.forEach(c => { const t = (c.querySelector(".ctitle") || c).textContent.toLowerCase(); const hit = !q || t.includes(q); c.hidden = !hit; if (hit) shown++; });
    let note = $("#livenote");
    if (q && !note) { note = document.createElement("p"); note.id = "livenote"; note.className = "hint"; const g = $("#app .grid"); g.parentNode.insertBefore(note, g); }
    if (note) { note.hidden = !q; note.textContent = shown ? `${shown} Treffer auf dieser Seite für „${q}“` : `Auf dieser Seite nichts zu „${q}“. Treffer aus allen Mediatheken stehen oben in der Liste.`; }
    return cards.length;
  };
  const sub = i => i.type === "episode" ? `${i.show ? i.show.title + " · " : ""}S${i.season_number} E${epNum(i)}`
    : [{movie: "Film", show: "Serie", artist: "Künstler", album: "Album", track: "Titel", video: "Video"}[i.type], i.year].filter(Boolean).join(" · ");
  const linkOf = i => i.type === "track" ? `/item/${i.parent_id}` : ["episode", "video"].includes(i.type) ? `/play/${i.id}` : `/item/${i.id}`;
  const render = (items, q) => {
    sel = -1;
    if (!q) { box.hidden = true; return; }
    box.innerHTML = (items.slice(0, 8).map((i, n) => `<a href="${linkOf(i)}" data-n="${n}"><span class="lsimg">${artwork(i, i.type === "episode")}</span><span class="lstext"><b>${esc(i.title)}</b><small>${esc(sub(i))}</small></span></a>`).join("")
      || `<div class="lsnone">Keine Treffer für „${esc(q)}“</div>`) + (items.length ? `<a class="lsall" href="/search?q=${encodeURIComponent(q)}">Alle ${items.length} Treffer anzeigen ›</a>` : "");
    box.hidden = false;
  };
  const run = async () => {
    const raw = input.value.trim(), q = raw.toLowerCase();
    const hasCards = filterCards(q);
    if (onSearchPage) {  // search page: update results in place
      history.replaceState(null, "", raw ? `/search?q=${encodeURIComponent(raw)}` : "/search");
      const my = ++seq; const app = $("#app");
      if (app) { await pages.search(app, raw); if (my !== seq) return; }
      return;
    }
    if (raw.length < 2) { box.hidden = true; return; }
    const my = ++seq;
    try { const items = await api(`/search?q=${encodeURIComponent(raw)}&shows=1`); if (my === seq && input.value.trim() === raw) render(items, raw); } catch {}
    void hasCards;
  };
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 200); });
  const updClear = addClearButton(input, () => { clearTimeout(timer); seq++; filterCards(""); box.hidden = true; box.innerHTML = ""; if (onSearchPage) run(); });
  input.addEventListener("focus", () => { if (box.innerHTML && input.value.trim().length >= 2 && !onSearchPage) box.hidden = false; });
  input.addEventListener("keydown", e => {
    const links = [...box.querySelectorAll("a")];
    if (e.key === "Escape") { input.value = ""; updClear(); filterCards(""); box.hidden = true; if (onSearchPage) run(); input.blur(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !box.hidden && links.length) {
      e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
      links.forEach((a, n) => a.classList.toggle("on", n === sel));
    } else if (e.key === "Enter" && sel >= 0 && links[sel]) { e.preventDefault(); location.href = links[sel].getAttribute("href"); }
  });
  form.addEventListener("submit", e => { if (onSearchPage) { e.preventDefault(); run(); } });
  document.addEventListener("click", e => { if (!form.contains(e.target)) box.hidden = true; });
}

// ---------------------------------------------------------------- top bar: avatar menu, notifications, card size, shortcuts

function initTopbar() {
  const P = LATERNA.prefs || {};
  document.body.classList.toggle("nowatched", P.watched_indicator === false);
  // phones: three posters per screen width instead of the chosen size
  const applyCard = () => document.documentElement.style.setProperty("--card", matchMedia("(max-width:700px)").matches ? "calc((100vw - 2.6em) / 3.15)" : (P.card_size || 160) + "px");
  applyCard(); window.addEventListener("resize", applyCard);
  const cs = $("#cardsize");
  if (cs) {
    cs.value = P.card_size || 160; let t;
    cs.oninput = () => { document.documentElement.style.setProperty("--card", cs.value + "px"); clearTimeout(t);
      t = setTimeout(() => api("/me/prefs", {method: "PUT", body: {card_size: +cs.value}}).catch(() => {}), 600); };
  }
  if (P.debug_level && P.debug_level !== "off") {
    window.addEventListener("error", e => api("/client-log", {method: "POST", body: {level: "error", message: `${e.message} @ ${e.filename}:${e.lineno}`}}).catch(() => {}));
    window.addEventListener("unhandledrejection", e => api("/client-log", {method: "POST", body: {level: "error", message: String(e.reason)}}).catch(() => {}));
  }
  const btn = $("#avatarbtn");
  if (!btn || !LATERNA.user) return;
  const badge = $("#notifbadge");
  let notes = null;
  const loadNotes = async () => { try { notes = await api("/notifications"); badge.hidden = !notes.unseen; badge.textContent = notes.unseen > 99 ? "99+" : notes.unseen; } catch {} };
  btn.onclick = e => {
    e.stopPropagation();
    if ($("#usermenu")) { $("#usermenu").remove(); return; }
    const u = LATERNA.user;
    const m = document.createElement("div"); m.id = "usermenu"; m.className = "usermenu";
    m.innerHTML = `<div class="umhead">${avatarHtml({name: u.display_name, avatar_url: u.avatar_url}, "big")}<b>${esc(u.display_name)}</b></div>
      <a href="/?tab=profile">Profil anschauen</a>
      <a href="/settings#probleme">Gemeldete Probleme</a><a href="#" data-a="apps">Laterna als App installieren</a>
      <a href="#" data-a="help">Hilfe</a><a href="#" data-a="keys">Tastaturkürzel</a>
      <a href="/settings#layout">Layout &amp; Design</a>
      ${document.body.dataset.skin !== "laterna" ? `<a href="/switch">Profil wechseln</a><a href="/settings">Einstellungen</a><a href="/logout">Abmelden</a>` : ""}`;
    document.body.appendChild(m);
    m.querySelectorAll("[data-a]").forEach(a => a.onclick = ev => { ev.preventDefault(); m.remove(); ({notes: showNotes, apps: showInstall, help: showHelp, keys: showShortcuts})[a.dataset.a](); });
    const close = ev => { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener("click", close); } };
    setTimeout(() => document.addEventListener("click", close), 0);
  };
  const showNotes = async () => {
    await loadNotes();
    const m = modal(`<h2>Ankündigungen</h2><div class="notes">${(notes.items || []).map(n => `<a class="note ${n.tip ? "tip" : ""}" href="${n.link || "#"}"><span>${n.icon}</span><div>${esc(n.text)}${n.at ? `<br><small class="muted">${fmtAgo(n.at)}</small>` : ""}</div></a>`).join("") || "<p class='muted'>Keine Neuigkeiten.</p>"}</div>
      <div class="row" style="margin-top:1em"><button id="nclose">Schließen</button></div>`);
    $("#nclose", m).onclick = () => m.remove();
    api("/notifications/seen", {method: "POST"}).then(() => { badge.hidden = true; }).catch(() => {});
  };
  document.addEventListener("keydown", e => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    if (document.querySelector(".modal")) return;  // a window is open: letters belong to it, they must not leave the page (e = Einstellungen)
    if (e.key === "/" || e.key === "s") { const q = $(".searchform input"); if (q) { e.preventDefault(); q.focus(); } }
    else if (e.key === "?") showShortcuts();
    else if (e.key === "h") location.href = "/";
    else if (e.key === "w") location.href = "/watchlist";
    else if (e.key === "e" && LATERNA.user.is_admin) location.href = "/settings";
  });
}

function showShortcuts() {
  const rows = [["/ oder s", "Suche"], ["h", "Startseite"], ["w", "Merkliste"], ["e", "Einstellungen (Admin)"], ["?", "Diese Übersicht"],
    ["Leertaste / k", "Player: Play/Pause"], ["← / →", "Player: −10 s / +10 s"], ["f", "Player: Vollbild"], ["m", "Player: Ton aus"], ["Esc", "Player verlassen / Dialog schließen"],
    ["← / → / Leertaste", "Fotos: blättern / Diashow"]];
  const m = modal(`<h2>Tastaturkürzel</h2><table>${rows.map(([k, d]) => `<tr><td><kbd>${esc(k)}</kbd></td><td>${esc(d)}</td></tr>`).join("")}</table><p><button id="kclose">Schließen</button></p>`);
  $("#kclose", m).onclick = () => m.remove();
}
function showHelp() {
  const m = modal(`<h2>Hilfe</h2><p>Laterna ist dein eigener Medienserver. Ein paar Einstiege:</p><ul class="helplist">
    <li><b>Mediatheken anlegen:</b> Einstellungen › Mediatheken › „Mediathek hinzufügen“: Quelle wählen, Typ und Pfad angeben.</li>
    <li><b>Poster &amp; Beschreibungen:</b> TMDB-Key unter Einstellungen › Metadaten-Agenten eintragen.</li>
    <li><b>Benutzer:</b> Einstellungen › Laterna Home für Familienmitglieder mit PIN, Einstellungen › Benutzer für eigene Konten mit E-Mail.</li>
    <li><b>Probleme:</b> Auf der Detailseite über „…“ › „Problem melden“. Admins sehen die Meldungen unter Einstellungen › Gemeldete Probleme.</li>
    <li><b>Entwickler:</b> <a href="/api/docs" target="_blank" style="color:var(--accent)">API-Dokumentation</a>, Webhooks unter Einstellungen › Webhooks.</li></ul>
    <p class="muted">Laterna ${esc(document.querySelector('link[href*="app.css"]').href.split("v=")[1] || "")}</p><p><button id="hclose">Schließen</button></p>`);
  $("#hclose", m).onclick = () => m.remove();
}
function showInstall() {
  const https = location.protocol === "https:" || ["localhost", "127.0.0.1"].includes(location.hostname);
  const m = modal(`<h2>Laterna als App</h2><div style="display:flex;gap:2em;align-items:center;flex-wrap:wrap">${DEVICES_SVG}<div style="flex:1;min-width:240px">
    <p>Laterna läuft in jedem Browser, auf Handy, Tablet, Computer und Smart-TV-Browsern. Als App installiert startet es ohne Adressleiste.</p>
    <ul class="helplist"><li><b>Android:</b> eigene Laterna-App, mit Downloads zum Offline-Schauen: <a href="/settings#mobile" style="color:var(--accent)">Einstellungen › Handy &amp; Tablet</a>. „App installieren“ im Browser-Menü legt dagegen nur eine Verknüpfung zur Webseite an.</li>
    <li><b>Windows, macOS, Linux:</b> eigene Desktop-App: <a href="/settings#desktop" style="color:var(--accent)">Einstellungen › Desktop-App</a>. Oder in Chrome / Edge das Symbol „App installieren“ rechts in der Adressleiste.</li>
    <li><b>iPhone / iPad (Safari):</b> Teilen › „Zum Home-Bildschirm“.</li>
    <li><b>Samsung-Fernseher:</b> eigene Laterna-App mit Fernbedienung, einspielen unter <a href="/settings#samsungtv" style="color:var(--accent)">Einstellungen › Samsung TV</a>.</li></ul>${https ? "" : `<p class="bad">Die Installation geht nur über HTTPS, also über deine öffentliche Adresse.</p>`}</div></div>
    <p><button id="iclose">Schließen</button></p>`);
  $("#iclose", m).onclick = () => m.remove();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

// ---------------------------------------------------------------- switch user (Laterna Home)

async function switchUser(app) {
  document.body.classList.add("fullpage");  // like the profile screen of the big streaming apps: no menu, no top bar
  let users;
  try { users = await api("/home/users"); }
  catch (e) { app.innerHTML = `<div class="switcher"><div class="empty"><b>⇄</b>${esc(e.message)}. <a href="/logout" style="color:var(--accent)">Abmelden</a> und mit einem anderen Konto anmelden.</div></div>`; return; }
  const canEdit = LATERNA.user.is_admin || users.some(u => u.can_manage);
  // from a child's profile: the person who runs the household manages (their PIN, then Laterna switches to them)
  const owner = canEdit ? null : users.find(u => u.manages_household && u.id !== LATERNA.user.id);
  const addHref = canEdit ? "/settings?add=profile#home" : "#", editHref = canEdit ? "/settings#home" : "#";
  const blockedNote = LATERNA.user.must_rename ? `<p class="switchnote" style="margin:-.6em 0 1.4em;color:#f2b134">Der Name „${esc(LATERNA.user.must_rename)}“ ist nicht mehr erlaubt. Wähle dieses Profil, um ihn zu ändern, oder ein anderes Profil.</p>` : "";
  app.innerHTML = `<div class="switcher"><h1>Wer schaut gerade?</h1>${blockedNote}<div class="switchgrid">${users.map(u => `<button class="switchuser ${u.id === LATERNA.user.id ? "me" : ""}" data-id="${u.id}">
      ${lanternFor({name: u.display_name, avatar_url: u.avatar_url})}<b>${esc(u.display_name)}</b><span>${u.must_rename ? "⚠ Name ändern" : u.has_pin ? "🔒 PIN" : u.is_guest ? "Gast" : "&nbsp;"}</span></button>`).join("")}
      ${canEdit || owner ? `<a class="switchuser switchadd" href="${addHref}" data-manage="add" title="Neues Profil anlegen">${lanternFor({add: true})}<b>Profil hinzufügen</b><span>&nbsp;</span></a>` : ""}</div>
    ${canEdit || owner ? `<a class="switchedit" href="${editHref}" data-manage="edit">Profile bearbeiten</a>` : ""}
    <p class="switchnote">Profile mit PIN fragen beim Wechsel danach. Anderes Konto? <a href="/logout" style="color:var(--accent)">Abmelden</a></p></div>`;
  const askPin = (title) => new Promise(res => {
    const m = modal(`<h2>${title}</h2><input id="pin" inputmode="numeric" maxlength="4" class="pininput" autofocus><p class="bad" id="pinerr"></p><div class="row"><button class="primary" id="pinok">Weiter</button><button id="pinx">Abbrechen</button></div>`);
    const i = $("#pin", m); i.focus();
    i.oninput = () => { if (i.value.length === 4) { m.remove(); res(i.value); } };
    $("#pinok", m).onclick = () => { m.remove(); res(i.value); }; $("#pinx", m).onclick = () => { m.remove(); res(undefined); };
  });
  app.querySelectorAll(".switchuser[data-id]").forEach(b => b.onclick = async () => {
    const u = users.find(x => x.id === +b.dataset.id);
    if (u.id === LATERNA.user.id) { location.href = LATERNA.user.must_rename ? "/rename" : "/"; return; }
    let pin = null;
    if (u.has_pin) { pin = await askPin(`PIN für ${esc(u.display_name)}`); if (pin === undefined) return; }
    try { await api("/home/switch", {method: "POST", body: {user_id: u.id, pin}}); sessionStorage.setItem("laterna.picked", "1"); location.href = u.must_rename ? "/rename" : "/"; }
    catch (e) { await uiAlert(e.message); }
  });
  if (owner) app.querySelectorAll("[data-manage]").forEach(a => a.onclick = async e => {
    e.preventDefault();
    let pin = null;
    if (owner.has_pin) { pin = await askPin(`PIN von ${esc(owner.display_name)} eingeben, um Profile zu verwalten`); if (pin === undefined) return; }
    try { await api("/home/switch", {method: "POST", body: {user_id: owner.id, pin}}); location.href = a.dataset.manage === "add" ? "/settings?add=profile#home" : "/settings#home"; }
    catch (err) { await uiAlert(err.message); }
  });
}

// ---------------------------------------------------------------- detail page (movie, show, season, episode, video)

async function detailPage(app, it) {
  const admin = LATERNA.user.is_admin;
  const playable = ["movie", "episode", "video"].includes(it.type);
  const pos = it.progress && !it.progress.watched && it.progress.position > 30 ? it.progress.position : 0;
  const watched = playable ? !!(it.progress && it.progress.watched) : (it.episode_count && !it.unwatched_count);
  const ex = it.extra || {};
  const crumbs = [it.library ? `<a href="/library/${it.library.id}">${esc(it.library.name)}</a>` : "", it.show ? `<a href="/item/${it.show.id}">${esc(it.show.title)}</a>` : "",
    it.parent && it.type === "episode" ? `<a href="/item/${it.parent.id}">${esc(it.parent.title)}</a>` : ""].filter(Boolean);
  const genres = (it.genres || "").split(",").map(s => s.trim()).filter(Boolean);
  const playTarget = playable ? `/play/${it.id}${pos ? "?t=" + Math.floor(pos) : ""}` : it.up_next ? `/play/${it.up_next.id}${it.up_next.position > 30 ? "?t=" + Math.floor(it.up_next.position) : ""}` : null;
  const creators = (ex.crew || []).filter(c => c.role === "Idee").map(c => c.name).slice(0, 3);
  const directors = (ex.crew || []).filter(c => c.role === "Regie").map(c => c.name).slice(0, 2);
  const director = it.type === "show" ? creators : directors;
  const runtime = it.duration ? fmtDur(it.duration) : ex.runtime ? fmtDur(ex.runtime * 60) : null;
  const bg = it.backdrop_url || it.thumb_url;
  const hasTrailer = ex.trailer_youtube || it.type === "movie" || it.type === "show";
  app.innerHTML = `<div class="dbg" style="${bg ? `background-image:url('${bg}')` : ""}"></div>
    <div class="detail">
      ${crumbs.length ? `<div class="dcrumbs">${crumbs.join(" › ")}</div>` : ""}
      <div class="dtop">
        <div class="dposter"><div class="dposterimg">${artwork(it, it.type === "episode")}${it.unwatched_count ? `<i class="ubadge">${it.unwatched_count}</i>` : ""}${watched ? `<i class="wbadge">✓</i>` : ""}</div>
          ${it.up_next ? `<a class="upnext" href="${playTarget}">Aktuell — S${it.up_next.season_number} · F${epNum(it.up_next)}</a>` : ""}</div>
        <div class="dmeta">
          ${it.title_logo_url ? `<img class="dlogo" src="${it.title_logo_url}" alt="${esc(it.type === "episode" && it.show ? it.show.title : it.title)}" onerror="this.remove()">` : ""}
          <h1 class="${it.title_logo_url ? "haslogo" : ""}">${it.type === "episode" ? `<span class="muted">S${it.season_number} · F${epNum(it)}</span> ` : ""}${esc(it.title)}${replacementBadge(it)}</h1>${replacementNote(it)}
          ${ex.tagline ? `<p class="tagline">${esc(ex.tagline)}</p>` : ""}
          <div class="dfacts">${fskOf(it) ? `<span class="crbadge" title="${it.rating_range ? "Freigaben der Staffeln" : "Altersfreigabe"}">${esc(fskLabel(fskOf(it)))}</span>` : ""}${[it.year, runtime, genres.slice(0, 3).join(", ") + (genres.length > 3 ? ", und mehr" : ""),
            it.type === "show" && it.season_count ? `${it.season_count} Staffel${it.season_count === 1 ? "" : "n"}` : null].filter(Boolean).map(t => `<span>${esc(t)}</span>`).join("")}</div>
          <div class="dratings">${it.rating ? `<span class="rt" title="TMDB-Bewertung (${ex.vote_count || "?"} Stimmen)"><b class="tmdb">TMDB</b> ${Math.round(it.rating * 10)}%</span>` : ""}
            ${it.user_rating && it.user_rating.avg ? `<span class="rt" title="Bewertung der Benutzer dieses Servers">${stars(it.user_rating.avg)} <small>${it.user_rating.count}×</small></span>` : ""}
            <button class="pillbtn" id="rate">💬 ${it.user_rating && it.user_rating.mine ? "Deine Bewertung " + (it.user_rating.mine.stars ? stars(it.user_rating.mine.stars) : "") : "Rezensieren &amp; Bewerten"}</button></div>
          <div class="dactions">
            ${playTarget ? `<a href="${playTarget}" class="playbtn">${ICON.play} ${pos || (it.up_next && it.up_next.position > 30) ? "Fortsetzen" : "Abspielen"}</a>` : ""}
            ${["movie", "show", "video"].includes(it.type) ? `<button class="iconbtn ${it.in_watchlist ? "on" : ""}" id="wl" title="${it.in_watchlist ? "Von der Merkliste entfernen" : "Zur Merkliste"}">${ICON.bookmark}</button>` : ""}
            ${hasTrailer ? `<button class="iconbtn" id="trailer" title="Trailer abspielen">${ICON.trailer}</button>` : ""}
            <button class="iconbtn ${watched ? "on" : ""}" id="watched" title="${watched ? "Als ungesehen markieren" : "Als gesehen markieren"}">${ICON.check}</button>
            ${admin ? `<button class="iconbtn" id="edit" title="Bearbeiten">${ICON.pencil}</button>` : ""}
            ${canOffline() && ["movie", "show", "season", "episode", "video"].includes(it.type) ? `<button class="iconbtn" id="offline" title="Offline verfügbar machen">${ICON.download}</button>` : ""}
            <button class="iconbtn" id="share" title="Link kopieren">${ICON.share}</button>
            <button class="iconbtn" id="more" title="Mehr">${ICON.dots}</button>
          </div>
          <div class="doverview" id="ov">${esc(it.overview || "")}</div>${(it.overview || "").length > 320 ? `<a href="#" class="moreov" id="moreov">Mehr ⌄</a>` : ""}
          <div class="dcredits">${director.length && it.type !== "show" ? `<div><span class="muted">Regie</span> ${director.map(esc).join(", ")}</div>` : ""}
            ${ex.studio ? `<div><span class="muted">Studio</span> ${esc(ex.studio)}</div>` : ""}
            ${ex.network && ex.network !== ex.studio ? `<div><span class="muted">Sender</span> ${esc(ex.network)}</div>` : ""}
            ${!playable && it.episode_video && it.episode_video.length ? `<div><span class="muted">Video</span> ${episodeVideo(it.episode_video)}</div>` : ""}
            ${playable && it.width ? `<div><span class="muted">Video</span> <span title="${esc(it.video_codec || "")}">${resLabel(it.width, it.height)}</span></div>` : ""}
            ${it.audio_langs ? `<div class="dlangs"><span class="muted">Sprachen</span> ${langsBlock(it.audio_langs)}</div>` : ""}
            ${playable && (it.streams || []).some(s => s.type === "audio") ? `<div class="dlangs"><span class="muted">Audio</span> ${audioLine(it.streams)}</div>${wrongTagLine(it.streams)}` : ""}
            ${!playable && it.episode_audio && it.episode_audio.length ? `<div class="dlangs"><span class="muted">Audio</span> ${audioLineEpisodes(it.episode_audio)}</div>` : ""}
            ${!playable && it.episode_subs && it.episode_subs.length ? `<div class="dlangs"><span class="muted">Untertitel</span> ${subsLine(it.episode_subs.map(l => ({type: "subtitle", language: l})))}</div>` : ""}
            ${playable && (it.streams || []).some(s => s.type === "subtitle") ? `<div class="dlangs"><span class="muted">Untertitel</span> ${subsLine(it.streams)}</div>` : ""}
            ${missingBlock(it.incomplete_detail)}</div>
          ${it.watched_by && it.watched_by.length ? `<p class="watchedby">Gesehen von ${it.watched_by.map(w => `<span class="avatar" title="${esc(w.username)} · ${fmtDate(w.at)}">${esc(w.username.slice(0, 1).toUpperCase())}</span>`).join("")} <span class="muted">${it.watched_by.map(w => esc(w.username.split("@")[0])).join(", ")}</span></p>` : ""}
        </div>
      </div>
      <div id="dsections"></div>
    </div>`;
  const sec = $("#dsections");
  // cast & crew
  const people = [...(ex.cast || []), ...(ex.crew || []).filter(c => !(ex.cast || []).some(x => x.name === c.name))];
  const castHtml = !people.length ? "" : (`<h2>Besetzung &amp; Crew</h2><div class="hscroll castrow">${people.map(p => `<a class="person" href="${p.id ? "/person/" + p.id : "/search?q=" + encodeURIComponent(p.name)}" title="${esc(p.name)}">
    <span class="pimg">${p.photo ? `<img src="${p.photo}" alt="" loading="lazy" onerror="this.replaceWith(document.createTextNode(this.dataset.i))" data-i="${esc(initials(p.name))}">` : esc(initials(p.name))}</span><b>${esc(p.name)}</b><small>${esc(p.role || "")}</small></a>`).join("")}</div>`);
  if (it.type === "movie" || it.type === "show") {
    // tabs like the big streaming apps: (Folgen) · Empfehlungen · Details  (Trailer: Knopf oben, kein eigener Reiter mehr)
    const tabs = [...(it.type === "show" ? [["folgen", "Folgen"]] : []), ["empf", "Empfehlungen"], ["details", "Details"]];
    sec.innerHTML = `<div class="dtabs">${tabs.map(([k, l]) => `<button class="dtab" data-tab="${k}">${l}</button>`).join("")}</div>` +
      tabs.map(([k]) => `<div class="dpane" data-pane="${k}" hidden></div>`).join("");
    const pane = k => sec.querySelector(`[data-pane="${k}"]`);
    const open = k => {
      sec.querySelectorAll(".dtab").forEach(b => b.classList.toggle("on", b.dataset.tab === k));
      sec.querySelectorAll(".dpane").forEach(d => d.hidden = d.dataset.pane !== k);
      history.replaceState(history.state, "", k === tabs[0][0] ? location.pathname + location.search : "#" + k);
    };
    sec.querySelectorAll(".dtab").forEach(b => b.onclick = () => open(b.dataset.tab));
    open(tabs.some(([k]) => "#" + k === location.hash) ? location.hash.slice(1) : tabs[0][0]);
    pane("details").innerHTML = detailsTab(it, ex, genres, runtime) + castHtml;
    if (it.type === "show") {
      const seasons = it.children.filter(c => c.type === "season");
      pane("folgen").innerHTML = `<h2>Staffeln</h2><div class="hscroll seasonpick">${seasons.map(s => card({...s, csub_override: `${s.episode_count || 0} Folgen`})).join("")}</div><div class="seasoneps"></div>`;
      // A season card only switches the episode list below; the show page stays. The choice is kept in the history
      // entry, so coming back from the player shows the same season again.
      const cards = [...pane("folgen").querySelectorAll(".seasonpick .card")];
      let shown = 0;
      const showSeason = s => {
        const n = ++shown;
        cards.forEach((c, i) => c.classList.toggle("selseason", seasons[i] === s));
        history.replaceState({...(history.state || {}), season: s.id}, "", location.href);
        const box = pane("folgen").querySelector(".seasoneps");
        box.innerHTML = `<h2>${esc(s.title)}</h2><p class="muted">Wird geladen …</p>`;
        Promise.all([api(`/items/${s.id}`), api(`/items?parent_id=${s.id}&sort=episode`)]).then(([si, eps]) => {
          if (n !== shown) return;
          // season facts: age rating, year, episodes, overview (video/languages are already shown for the whole show above)
          const facts = [fskOf(si) ? `<span class="crbadge">${esc(fskLabel(fskOf(si)))}</span>` : "",
            ...[si.year, `${si.episode_count || eps.length} Folge${(si.episode_count || eps.length) === 1 ? "" : "n"}`].filter(Boolean).map(t => `<span>${esc(t)}</span>`)].join("");
          const ov = si.overview || "";
          box.innerHTML = `<div class="seasoninfo"><h2>${esc(si.title)}</h2>
            <div class="dfacts">${facts}</div>
            ${ov ? `<div class="doverview">${esc(ov)}</div>${ov.length > 320 ? `<a href="#" class="moreov">Mehr ⌄</a>` : ""}` : ""}
            ${LATERNA.user && eps.length ? `<div class="seasonact"><button class="pillbtn" id="seasonw" data-id="${si.id}" data-name="${esc(si.season_number != null ? "Staffel " + si.season_number : si.title)}"></button></div>` : ""}</div>`
            + episodeList(eps);
          syncSeasonBtn();
          const sw = box.querySelector("#seasonw");
          if (sw) sw.onclick = async () => {
            if (sw.disabled) return;
            const v = sw.dataset.v === "1";
            sw.disabled = true;
            try { await api(`/items/${sw.dataset.id}/watched?value=${v}`, {method: "POST"}); } catch (err) { sw.disabled = false; return toast(err.message || "Fehler"); }
            sw.disabled = false;
            box.querySelectorAll(".eplist .epwatch").forEach(t => applyEpWatched(t, v));
            watchedChanged();
            refreshShowSeen(it.id);
            toast(v ? `${sw.dataset.name} als gesehen markiert` : `${sw.dataset.name} als ungesehen markiert`);
          };
          const mo = box.querySelector(".moreov");
          if (mo) mo.onclick = e => { e.preventDefault(); const o = box.querySelector(".doverview"); o.classList.toggle("open"); mo.textContent = o.classList.contains("open") ? "Weniger ⌃" : "Mehr ⌄"; };
        }).catch(e => { if (n === shown) box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; });
      };
      cards.forEach((c, i) => c.onclick = e => { if (e.ctrlKey || e.metaKey || e.shiftKey || e.button) return; e.preventDefault(); showSeason(seasons[i]); });
      const cur = seasons.find(s => history.state && s.id === history.state.season)
        || seasons.find(s => it.up_next && s.season_number === it.up_next.season_number) || seasons[0];
      if (cur) showSeason(cur);
    }
    pane("empf").innerHTML = `<p class="muted">Wird geladen …</p>`;
    api(`/items/${it.id}/related`).then(r => {
      pane("empf").innerHTML = r.items.length ? `<div class="relgrid posters">${r.items.map(x => card(x)).join("")}</div>` : `<p class="muted">Keine passenden Titel in deinen Mediatheken.</p>`;
    }).catch(e => { pane("empf").innerHTML = `<p class="bad">${esc(e.message)}</p>`; });
  } else {
    if (it.type !== "season") sec.insertAdjacentHTML("beforeend", castHtml);
    if (it.type === "season") {
      const seasons = await api(`/items?parent_id=${it.parent.id}&type=season&sort=episode`);
      sec.insertAdjacentHTML("beforeend", `<div class="seasons">${seasons.map(s => `<a href="/item/${s.id}" class="${s.id === it.id ? "active" : ""}">${esc(s.title)}</a>`).join("")}</div>` + episodeList(it.children));
    }
  }
  // bindings
  const mo = $("#moreov"); if (mo) mo.onclick = e => { e.preventDefault(); $("#ov").classList.toggle("open"); mo.textContent = $("#ov").classList.contains("open") ? "Weniger ⌃" : "Mehr ⌄"; };
  const wl = $("#wl"); if (wl) wl.onclick = async () => { await api(`/items/${it.id}/watchlist`, {method: it.in_watchlist ? "DELETE" : "POST"}); location.reload(); };
  $("#watched").onclick = async () => { await api(`/items/${it.id}/watched?value=${!$("#watched").classList.contains("on")}`, {method: "POST"}); watchedChanged(); location.reload(); };
  $("#share").onclick = async () => { const url = location.origin + "/item/" + it.id; try { await navigator.clipboard.writeText(url); toast("Link kopiert"); } catch { await uiPrompt("Link:", url); } };
  $("#rate").onclick = () => ratingDialog(it);
  const off = $("#offline"); if (off) off.onclick = () => offlineDialog(it);
  const tr = $("#trailer"); if (tr) tr.onclick = () => trailerDialog(it);
  const ed = $("#edit"); if (ed) ed.onclick = () => editDialog(it);
  $("#more").onclick = e => moreMenu(e.currentTarget, it, pos);
  if (it.type === "show" && LATERNA.prefs.theme_music) {
    const a = new Audio(`/api/items/${it.id}/theme`); a.volume = 0.35; a.play().catch(() => {});
    window.addEventListener("beforeunload", () => a.pause());
  }
}

function detailsTab(it, ex, genres, runtime) {
  const crew = role => (ex.crew || []).filter(c => c.role === role).map(c => esc(c.name));
  const facts = [
    ["Laufzeit", runtime && it.type === "movie" ? esc(runtime) : ""],
    [it.type === "show" ? "Erstausstrahlung" : "Erscheinungsjahr", it.year ? esc(it.year) : ""],
    ["Staffeln", it.type === "show" && it.season_count ? `${it.season_count} · ${it.episode_count || 0} Folgen` : ""],
    ["Altersfreigabe", fskOf(it) ? esc(fskLabel(fskOf(it))) : ""],
    ["Genre", genres.map(esc).join(", ")],
    [it.type === "show" ? "Idee" : "Regie", crew(it.type === "show" ? "Idee" : "Regie").join(", ")],
    ["Drehbuch", crew("Drehbuch").join(", ")],
    ["Darsteller", (ex.cast || []).slice(0, 8).map(c => esc(c.name)).join(", ")],
    ["Studio", ex.studio ? esc(ex.studio) : ""],
    ["Sender", ex.network && ex.network !== ex.studio ? esc(ex.network) : ""],
    ["Bewertung", it.rating ? `TMDB ${Math.round(it.rating * 10)}%${ex.vote_count ? ` (${ex.vote_count} Stimmen)` : ""}` : ""],
  ].filter(f => f[1]);
  return `<div class="dinfo"><div><h2>${esc(it.title)}</h2><p>${esc(it.overview || "")}</p></div>
    <dl>${facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl></div>`;
}

function videoDialog(v) {
  if (v.local && !v.playable) { location.href = v.url; return; }
  const m = modal(`<div class="trailerbox">${v.local ? `<video src="${v.url}" controls autoplay></video>` :
    `<iframe src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.key)}?autoplay=1" allow="autoplay; fullscreen" allowfullscreen></iframe>`}</div>
    <div class="row" style="margin-top:.8em"><span class="muted">${esc(v.name)} · ${esc(v.type)}</span><span style="flex:1"></span><button id="tx">Schließen</button></div>`, "trailermodal");
  $("#tx", m).onclick = () => m.remove();
}

function initials(name) {
  const w = String(name || "?").replace(/[^\p{L}\p{N} ]/gu, " ").trim().split(/\s+/).filter(Boolean);
  return ((w[0] || "?")[0] + (w.length > 1 ? w[w.length - 1][0] : "")).toUpperCase();
}

function toast(text) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = text; document.body.appendChild(t);
  setTimeout(() => t.classList.add("on"), 10); setTimeout(() => { t.classList.remove("on"); setTimeout(() => t.remove(), 300); }, 2200);
}

function ratingDialog(it) {
  const mine = (it.user_rating && it.user_rating.mine) || {};
  let val = mine.stars || 0;
  const m = modal(`<h2>${esc(it.title)} bewerten</h2><div class="starpick">${[1, 2, 3, 4, 5].map(i => `<span class="st" data-v="${i}">★</span>`).join("")}<small id="sv"></small></div>
    <label>Rezension (optional)</label><textarea id="rtext" rows="5" style="width:100%">${esc(mine.review || "")}</textarea>
    <p class="hint">Andere Benutzer sehen deine Rezension, wenn du deine Aktivität teilst (Einstellungen › Konto).</p>
    <div class="row"><button class="primary" id="rsave">Speichern</button>${mine.stars || mine.review ? `<button class="danger" id="rdel">Entfernen</button>` : ""}<button id="rx">Abbrechen</button></div>`);
  const sp = m.querySelectorAll(".starpick span");
  const paint = v => { sp.forEach((s, i) => s.className = "st " + (v >= i + 1 ? "full" : v >= i + 0.5 ? "half" : "")); $("#sv", m).textContent = v ? v + " / 5" : ""; };
  sp.forEach(s => { s.onclick = e => { const r = e.target.getBoundingClientRect(); val = +s.dataset.v - (e.clientX - r.left < r.width / 2 ? 0.5 : 0); paint(val); };
    s.onmousemove = e => { const r = e.target.getBoundingClientRect(); paint(+s.dataset.v - (e.clientX - r.left < r.width / 2 ? 0.5 : 0)); }; });
  m.querySelector(".starpick").onmouseleave = () => paint(val);
  paint(val);
  $("#rx", m).onclick = () => m.remove();
  $("#rsave", m).onclick = async () => { await api(`/items/${it.id}/rating`, {method: "PUT", body: {stars: val || null, review: $("#rtext", m).value}}); location.reload(); };
  const d = $("#rdel", m); if (d) d.onclick = async () => { await api(`/items/${it.id}/rating`, {method: "PUT", body: {stars: null, review: ""}}); location.reload(); };
}

async function trailerDialog(it) {
  let local = null;
  if (it.type === "movie") { try { local = (await api(`/items/${it.id}/playback-info`)).trailer; } catch {} }
  if (it.type === "show") {  // lokaler Trailarr-Trailer der Serie: nur pruefen, ob es ihn gibt (Download sofort abbrechen)
    try { const r = await fetch(`/api/items/${it.id}/trailer`); if (r.body) r.body.cancel(); if (r.ok) local = {url: `/api/items/${it.id}/trailer`}; } catch {}
  }
  const yt = it.extra && it.extra.trailer_youtube;
  if (!local && !yt) { toast("Kein Trailer gefunden (lokal oder bei TMDB)"); return; }
  const m = modal(`<div class="trailerbox">${local ? `<video src="${local.url}" controls autoplay></video>` :
    `<iframe src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(yt)}?autoplay=1" allow="autoplay; fullscreen" allowfullscreen></iframe>`}</div>
    <div class="row" style="margin-top:.8em"><span class="muted">${local ? "Lokaler Trailer" : "Trailer von YouTube"}</span><span style="flex:1"></span><button id="tx">Schließen</button></div>`, "trailermodal");
  $("#tx", m).onclick = () => m.remove();
}

function editDialog(it) {
  const m = modal(`<h2>${esc(it.title)} bearbeiten</h2><div class="settings">
    <label>Titel</label><input id="e_t" value="${esc(it.title)}" style="width:100%">
    <div class="cols"><div><label>Jahr</label><input id="e_y" type="number" value="${esc(it.year || "")}"></div><div><label>Altersfreigabe${it.type === "season" ? " dieser Staffel" : ""}</label><input id="e_c" value="${esc(it.rating_inherited ? "" : (it.content_rating || ""))}" placeholder="${it.type === "season" ? esc("leer = wie Serie" + (it.content_rating ? " (" + it.content_rating + ")" : "")) : "z. B. 12"}"></div></div>
    ${it.type === "show" ? `<p class="hint">Staffeln können eine eigene Freigabe haben: Staffel öffnen › Bearbeiten. Die Serie zeigt dann die Spanne, z. B. „FSK 12–16“.</p>` : ""}
    <label>Genres (durch Komma getrennt)</label><input id="e_g" value="${esc(it.genres || "")}" style="width:100%">
    <label>Beschreibung</label><textarea id="e_o" rows="6">${esc(it.overview || "")}</textarea>
    <label>Bilder</label><div class="row" style="align-items:center;gap:.6em;flex-wrap:wrap"><button type="button" id="e_art">Poster &amp; Hintergrund ändern…</button><span class="muted">oder Poster-Datei:</span><input type="file" id="e_p" accept="image/*"></div>
    <p class="hint">Manuelle Änderungen bleiben bei späteren Scans erhalten. „⋯ › Metadaten neu laden“ holt die Daten wieder von TMDB.</p></div>
    <div class="row"><button class="primary" id="esave">Speichern</button><button id="ex">Abbrechen</button></div>`);
  $("#ex", m).onclick = () => m.remove();
  const art = $("#e_art", m); if (art) art.onclick = () => { m.remove(); artworkDialog(it); };
  $("#esave", m).onclick = async () => {
    try {
      await api(`/items/${it.id}/metadata`, {method: "PUT", body: {title: $("#e_t", m).value, year: +$("#e_y", m).value || null, genres: $("#e_g", m).value, overview: $("#e_o", m).value, content_rating: $("#e_c", m).value}});
      const f = $("#e_p", m).files[0];
      if (f) { const fd = new FormData(); fd.append("file", f); const r = await fetch(`/api/items/${it.id}/poster`, {method: "POST", body: fd}); if (!r.ok) throw new Error("Poster-Upload fehlgeschlagen"); }
      location.reload();
    } catch (e) { await uiAlert(e.message); }
  };
}

function moreMenu(anchor, it, pos) {
  if ($("#moremenu")) { $("#moremenu").remove(); return; }
  const admin = LATERNA.user.is_admin, playable = ["movie", "episode", "video"].includes(it.type);
  const entries = [
    playable && pos ? ["fromstart", "Von vorne abspielen"] : null,
    ["report", "Problem melden"],
    admin ? ["refresh", "Metadaten neu laden"] : null, admin && ["movie", "show"].includes(it.type) ? ["identify", "Richtigen Titel zuordnen…"] : null,
    admin && ["movie", "show", "season"].includes(it.type) ? ["artwork", "Bilder ändern…"] : null,
    admin && ["episode", "video"].includes(it.type) ? ["epimage", "Bild ändern…"] : null,
    admin && ["movie", "episode", "video", "show", "season"].includes(it.type) ? ["optimize", "Optimieren…"] : null,
    admin && ["movie", "episode", "video", "show", "season"].includes(it.type) ? ["offprep", "Offline bereitstellen…"] : null,
    admin && ["movie", "episode", "video", "show", "season"].includes(it.type) ? ["audiolang", "Tonsprache prüfen"] : null,
    admin && playable ? ["delete", "Datei löschen…"] : null,
  ].filter(Boolean);
  const m = document.createElement("div"); m.id = "moremenu"; m.className = "usermenu small";
  m.innerHTML = entries.map(([k, l]) => `<a href="#" data-k="${k}">${l}</a>`).join("");
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect(); m.style.top = (r.bottom + window.scrollY + 6) + "px"; m.style.left = (r.left + window.scrollX) + "px"; m.style.right = "auto";
  const close = ev => { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener("click", close); } };
  setTimeout(() => document.addEventListener("click", close), 0);
  m.querySelectorAll("[data-k]").forEach(a => a.onclick = async e => {
    e.preventDefault(); m.remove();
    const k = a.dataset.k;
    if (k === "fromstart") location.href = `/play/${it.id}?t=0`;
    if (k === "refresh") { await api(`/items/${it.id}/refresh?force=true`, {method: "POST"}); location.reload(); }
    if (k === "identify") identifyDialog(it);
    if (k === "artwork") artworkDialog(it);
    if (k === "epimage") episodePictureDialog(it.id);
    if (k === "report") reportDialog(it);
    if (k === "optimize") optimizeDialog(it);
    if (k === "offprep") offlineDialog(it, true);
    if (k === "audiolang") {
      try {
        const r = await api(`/items/${it.id}/check-audio-language`, {method: "POST"});
        toast(!r.files ? "Keine Dateien zum Prüfen" : `${r.files === 1 ? "Datei wird" : r.files + " Dateien werden"} geprüft${r.paused ? ", sobald niemand mehr schaut" : ""}. Ergebnis: Einstellungen › Erkannte Sprachen`);
      } catch (err) { await uiAlert(err.message); }
    }
    if (k === "delete") {
      if (!await uiConfirm(`Datei wirklich vom Datenträger löschen?\n${it.filename || it.title}\nDas lässt sich nicht rückgängig machen.`)) return;
      try { await api(`/items/${it.id}/delete-file`, {method: "POST", body: {confirm: true}}); location.href = it.library ? `/library/${it.library.id}` : "/"; } catch (err) { await uiAlert(err.message); }
    }
  });
}

// poster and background of a movie/show/season: pick one of TMDB's pictures or upload an own one (admin, no AI needed)
async function artworkDialog(it) {
  const label = {movie: "Film", show: "Serie", season: "Staffel"}[it.type] || "";
  const m = modal(`<h2>Bilder ändern: ${esc(it.title)}</h2>
    <div class="arttabs"><button class="on" data-kind="poster">Poster</button><button data-kind="backdrop">Hintergrund</button>${it.type === "show" ? `<button data-kind="seasons">Staffeln</button>` : ""}${["show", "season"].includes(it.type) ? `<button data-kind="episodes">Folgen</button>` : ""}</div>
    <div class="artcur" id="artcur"></div>
    <div class="artup"><label class="btnlike">Eigenes Bild hochladen…<input type="file" id="artfile" accept="image/*" hidden></label><span class="muted" id="artinfo">Lade Bilder von TMDB…</span></div>
    <div class="artgrid" id="artgrid"></div>
    <div class="row"><button id="artx">Schließen</button></div>`, "artmodal");
  $("#artx", m).onclick = () => m.remove();
  let kind = "poster", data = null, changed = false;
  const done = () => { changed = true; toast("Bild geändert"); setTimeout(() => location.reload(), 700); };
  // tab "Folgen" (show/season): every episode with its picture, a click opens the picture dialog of that episode
  let seasons = null;
  const renderEpisodes = async sid => {
    const g = $("#artgrid", m); g.className = "artgrid backdrop"; $("#artcur", m).innerHTML = "";
    $(".artup", m).hidden = true;
    if (!seasons) seasons = it.type === "season" ? [it] : await api(`/items?parent_id=${it.id}&type=season&sort=episode`);
    sid = sid || (seasons[0] && seasons[0].id);
    $("#artcur", m).innerHTML = seasons.length > 1 ? `<select id="artseason">${seasons.map(x => `<option value="${x.id}" ${x.id === sid ? "selected" : ""}>${esc(x.title)}</option>`).join("")}</select>` : "";
    const sel = $("#artseason", m); if (sel) sel.onchange = () => renderEpisodes(+sel.value);
    if (!sid) { g.innerHTML = `<p class="muted">Keine Folgen.</p>`; return; }
    g.innerHTML = `<p class="muted">Lade Folgen…</p>`;
    const eps = await api(`/items?parent_id=${sid}&sort=episode`);
    g.innerHTML = eps.map(e => `<button class="artpick" data-ep="${e.id}" title="Bild dieser Folge ändern"><img src="${e.backdrop_url || `/api/items/${e.id}/image/thumb`}" alt="" loading="lazy"><i>${epNum(e) || ""} ${esc(e.title)}</i></button>`).join("") || `<p class="muted">Keine Folgen.</p>`;
  };
  // tab "Staffeln" (show): every season with its poster (or the frame grab shown instead), a click opens the picture
  // dialog of that season - the show page has no own season page any more, so this is the way to a season's pictures
  const renderSeasons = async () => {
    const g = $("#artgrid", m); g.className = "artgrid poster"; $("#artcur", m).innerHTML = "";
    $(".artup", m).hidden = true;
    g.innerHTML = `<p class="muted">Lade Staffeln…</p>`;
    if (!seasons) seasons = await api(`/items?parent_id=${it.id}&type=season&sort=episode`);
    if (kind !== "seasons") return;
    g.innerHTML = seasons.map(s => `<button class="artpick" data-season="${s.id}" title="Bilder dieser Staffel ändern"><img src="${s.poster_url || s.thumb_url || ""}" alt="" loading="lazy"><i>${esc(s.title)}${s.poster_url ? "" : " · kein Poster"}</i></button>`).join("") || `<p class="muted">Keine Staffeln.</p>`;
  };
  const render = () => {
    $(".artup", m).hidden = false;
    if (kind === "seasons") { $("#artinfo", m).textContent = ""; renderSeasons(); return; }
    if (kind === "episodes") { $("#artinfo", m).textContent = ""; renderEpisodes(); return; }
    const cur = kind === "poster" ? it.poster_url : it.backdrop_url;
    $("#artcur", m).innerHTML = cur ? `<span class="muted">Aktuell:</span><img src="${cur}" alt="" class="${kind}">${data && (data.manual || []).includes(kind) ? `<button id="artreset" title="Eigenes oder ausgewähltes Bild entfernen – Laterna nimmt wieder das automatische (Bild im Ordner, TMDB, Radarr/Sonarr)">Auf Standard zurücksetzen</button>` : ""}` : `<span class="muted">Aktuell kein ${kind === "poster" ? "Poster" : "Hintergrundbild"}.</span>`;
    const rb = $("#artreset", m);
    if (rb) rb.onclick = async () => {
      if (!await uiConfirm(`${kind === "poster" ? "Poster" : "Hintergrund"} auf das automatische Bild zurücksetzen?`)) return;
      rb.disabled = true; rb.textContent = "Setze zurück …";
      try { const r = await api(`/items/${it.id}/artwork?kind=${kind}`, {method: "DELETE"}); changed = true;
        toast(r.source ? "Standardbild wiederhergestellt" : "Bild entfernt – es gibt kein automatisches"); setTimeout(() => location.reload(), 700); }
      catch (err) { rb.disabled = false; rb.textContent = "Auf Standard zurücksetzen"; await uiAlert(err.message); }
    };
    const list = data ? data[kind === "poster" ? "posters" : "backdrops"] : [];
    const bySrc = {}; list.forEach(x => { const s = (x.src || "TMDB").replace(" (Serie)", "").replace(/^Seerr:.*/, "Seerr"); bySrc[s] = (bySrc[s] || 0) + 1; });
    const srcText = Object.entries(bySrc).map(([s, n]) => `${n} von ${s}`).join(", ");
    $("#artinfo", m).textContent = !data ? "Lade Bilder …"
      : list.length ? `${list.length} Bilder (${srcText}) – anklicken zum Übernehmen${data.tmdb ? "" : ` · dieser ${label} ist keinem TMDB-Eintrag zugeordnet`}`
      : data.arr_error ? `${data.tmdb ? "TMDB hat dafür keine Bilder" : `Dieser ${label} ist keinem TMDB-Eintrag zugeordnet`}, und ${data.arr_error}.`
      : !data.tmdb ? `Dieser ${label} ist keinem TMDB-Eintrag zugeordnet, und Radarr/Sonarr haben kein Bild dafür – nur Hochladen möglich.` : "TMDB, Radarr und Sonarr haben dafür keine Bilder.";
    const g = $("#artgrid", m); g.className = `artgrid ${kind}`;
    g.innerHTML = list.map(x => `<button class="artpick" data-path="${esc(x.path)}" title="${x.src && x.src !== "TMDB" ? esc(x.src) : `${x.w || "?"}×${x.h || "?"}${x.lang ? " · " + x.lang : " · ohne Text"}`}"><img src="${esc(x.thumb)}" alt="" loading="lazy">${x.src && x.src !== "TMDB" ? `<i>${esc(x.src)}</i>` : x.lang ? `<i>${esc(x.lang)}</i>` : ""}</button>`).join("");
  };
  m.querySelectorAll(".arttabs button").forEach(b => b.onclick = () => {
    kind = b.dataset.kind; m.querySelectorAll(".arttabs button").forEach(x => x.classList.toggle("on", x === b)); render();
  });
  $("#artgrid", m).onclick = async e => {
    const b = e.target.closest(".artpick"); if (!b || changed) return;
    if (b.dataset.ep) { m.remove(); episodePictureDialog(+b.dataset.ep); return; }
    if (b.dataset.season) { const s = seasons.find(x => x.id === +b.dataset.season); m.remove(); artworkDialog({...s, title: `${it.title} – ${s.title}`}); return; }
    const asDefault = await askArtDefault(b.querySelector("img")?.src || "", kind);
    if (asDefault === null) return;
    b.classList.add("busy");
    try { await api(`/items/${it.id}/artwork`, {method: "POST", body: {kind, path: b.dataset.path, default: asDefault}}); done(); }
    catch (err) { b.classList.remove("busy"); await uiAlert(err.message); }
  };
  $("#artfile", m).onchange = async e => {
    const f = e.target.files[0]; e.target.value = ""; if (!f || !["poster", "backdrop"].includes(kind)) return;  // Staffeln/Folgen: erst eine wählen
    const url = URL.createObjectURL(f), asDefault = await askArtDefault(url, kind);
    URL.revokeObjectURL(url);
    if (asDefault === null) return;
    const fd = new FormData(); fd.append("file", f);
    const r = await fetch(`/api/items/${it.id}/${kind}?default=${asDefault}`, {method: "POST", body: fd});
    if (r.ok) done(); else await uiAlert("Hochladen fehlgeschlagen" + (await r.json().then(j => j.detail ? ": " + j.detail : "", () => "")));
  };
  render();
  try { data = await api(`/items/${it.id}/artwork`); } catch (err) { data = {tmdb: false, posters: [], backdrops: []}; }
  render();
}

function stillBlocked(it) {
  const ex = it.extra || {};
  return !!(ex.still_blocked || (ex.blocked_stills && ex.blocked_stills.length));
}

// Picture of an episode/video (admin, no AI needed): another still from the file, own upload, block a wrong TMDB
// picture (it never comes back, not even with the next metadata update) or back to the automatic picture.
// "🖼 Bild" button on the episode picture in the list: it sits inside the play link, so stop the click on the window
// in the capture phase (before the link, the player frame and every other handler) and open the picture dialog
// Back/forward restores pages from the browser's back-forward cache with their old content (a series marked as watched
// still showed the eye on the home page): such a restored page loads fresh
window.addEventListener("pageshow", e => { if (e.persisted) refreshSeen(); });

// Watched/unwatched changed in one Laterna page: every other open page (home, library in another tab or window) shows
// it too - a visible one reloads within a moment, a hidden one as soon as it is looked at again (user wish 2026-11-21)
const WATCH_KEY = "laterna.watchedChanged";
function watchedChanged() { try { localStorage.setItem(WATCH_KEY, String(Date.now())); } catch (e) {} }
// fetch the current watched state of every card / episode tick on this page and swap only the symbols - no reload
async function refreshSeen() {
  const cards = [...document.querySelectorAll(".card[data-item]")], ticks = [...document.querySelectorAll(".epwatch[data-w]")];
  const ids = [...new Set([...cards.map(c => c.dataset.item), ...ticks.map(b => b.dataset.w)])];
  const st = {};
  for (let i = 0; i < ids.length; i += 400) Object.assign(st, await api(`/seen-state?ids=${ids.slice(i, i + 400).join(",")}`));
  cards.forEach(c => {
    const it = st[c.dataset.item], po = c.querySelector(".poster");
    if (!it || !po) return;
    po.querySelectorAll(".seenc,.bar").forEach(x => x.remove());
    if (!c.hasAttribute("data-noseen")) po.insertAdjacentHTML("beforeend", seenBadge(it));  // not in "Weiterschauen"
    const p = it.progress, pct = p && !p.watched && it.duration ? Math.min(100, p.position / it.duration * 100) : 0;
    if (pct) po.insertAdjacentHTML("beforeend", `<div class="bar"><i style="width:${pct}%"></i></div>`);
  });
  ticks.forEach(b => {
    const it = st[b.dataset.w];
    if (!it) return;
    const on = !!(it.progress && it.progress.watched);
    if (on !== b.classList.contains("on")) applyEpWatched(b, on);
  });
}
(() => {
  if (/^\/play\//.test(location.pathname) || window.top !== window) return;  // never under a running player
  let stale = false, timer = null;
  const refresh = () => { refreshSeen().catch(() => {}); };
  window.addEventListener("storage", e => {
    if (e.key !== WATCH_KEY) return;
    if (document.hidden) { stale = true; return; }
    clearTimeout(timer); timer = setTimeout(refresh, 600);  // several clicks in a row: reload once
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && stale) { stale = false; refresh(); } });
})();

window.addEventListener("click", e => {
  const w = e.target.closest && e.target.closest(".epwatch");
  if (w) { e.preventDefault(); e.stopImmediatePropagation(); toggleEpWatched(w); return; }
  const b = e.target.closest && e.target.closest(".epbadimg");
  if (!b) return;
  e.preventDefault(); e.stopImmediatePropagation();
  episodePictureDialog(+b.dataset.id);
}, true);
window.addEventListener("keydown", e => {
  const w = e.target.closest && e.target.closest(".epwatch");
  if (w && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopImmediatePropagation(); toggleEpWatched(w); return; }
  const b = e.target.closest && e.target.closest(".epbadimg");
  if (b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); e.stopImmediatePropagation(); episodePictureDialog(+b.dataset.id); }
}, true);
["pointerdown", "mousedown", "auxclick"].forEach(t => window.addEventListener(t, e => {
  if (e.target.closest && e.target.closest(".epbadimg,.epwatch")) e.stopImmediatePropagation();
}, true));

async function episodePictureDialog(id) {
  const it = await api(`/items/${id}`);
  const blocked = stillBlocked(it), fromTmdb = !!(it.extra || {}).still_src && !!it.backdrop_url;
  const cur = it.backdrop_url || `/api/items/${it.id}/image/thumb`;
  const m = modal(`<h2>Bild: ${esc(it.title)}</h2>
    <div class="artcur"><span class="muted">Aktuell:</span><img src="${cur}" alt="" class="backdrop"><span class="muted">${it.backdrop_url ? (fromTmdb ? "Bild von TMDB" : "gewähltes/geladenes Bild") : "automatisches Standbild aus der Datei"}${blocked ? " · TMDB-Bild gesperrt" : ""}</span></div>
    <div class="artup">
      <button id="epf">Anderes Standbild aus der Folge wählen…</button>
      <label class="btnlike">Eigenes Bild hochladen…<input type="file" id="epup" accept="image/*" hidden></label>
      ${it.backdrop_url && it.type === "episode" ? `<button id="epblock" title="Löscht das Bild und lädt es nie wieder von TMDB">Bild ist falsch – sperren</button>` : ""}
      ${blocked ? `<button id="epunblock">Sperre aufheben</button>` : ""}
      ${it.backdrop_url ? `<button id="epreset">Automatisches Standbild</button>` : ""}
    </div>
    <p class="muted" id="epinfo"></p>
    <div class="artgrid backdrop" id="epgrid"></div>
    <div class="row"><button id="epx">Schließen</button></div>`, "artmodal");
  const done = msg => { toast(msg); setTimeout(() => location.reload(), 700); };
  const run = async (fn, msg) => { try { await fn(); done(msg); } catch (err) { await uiAlert(err.message); } };
  $("#epx", m).onclick = () => m.remove();
  const bl = $("#epblock", m);
  if (bl) bl.onclick = () => run(() => api(`/items/${it.id}/still/block`, {method: "POST"}), "Bild gesperrt – jetzt Standbild aus der Datei");
  const ub = $("#epunblock", m);
  if (ub) ub.onclick = () => run(() => api(`/items/${it.id}/still/block`, {method: "DELETE"}), "Sperre aufgehoben, das Bild wird neu geladen");
  const rs = $("#epreset", m);
  if (rs) rs.onclick = () => run(() => api(`/items/${it.id}/backdrop`, {method: "DELETE"}), "Automatisches Standbild");
  $("#epup", m).onchange = e => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    run(async () => { const r = await fetch(`/api/items/${it.id}/backdrop`, {method: "POST", body: fd}); if (!r.ok) throw new Error("Hochladen fehlgeschlagen"); }, "Bild übernommen");
  };
  $("#epf", m).onclick = async () => {
    const info = $("#epinfo", m), g = $("#epgrid", m);
    $("#epf", m).disabled = true; info.textContent = "Erzeuge Standbilder aus der Datei… (einige Sekunden)"; g.innerHTML = "";
    try {
      const {frames} = await api(`/items/${it.id}/frames`, {method: "POST"});
      info.textContent = "Anklicken zum Übernehmen:";
      g.innerHTML = frames.map(f => `<button class="artpick" data-n="${f.n}" title="bei ${fmtDur(f.at)}"><img src="${f.url}" alt=""><i>${fmtDur(f.at)}</i></button>`).join("");
      g.onclick = ev => { const b = ev.target.closest(".artpick"); if (!b) return; b.classList.add("busy"); run(() => api(`/items/${it.id}/frames/${b.dataset.n}/use`, {method: "POST"}), "Standbild übernommen"); };
    } catch (err) { info.textContent = err.message; }
    $("#epf", m).disabled = false;
  };
}

async function reportDialog(it) {
  const {kinds} = await api("/reports");
  const m = modal(`<h2>Problem melden: ${esc(it.title)}</h2><div class="settings"><label>Was stimmt nicht?</label><select id="rk" style="width:100%">${Object.entries(kinds).map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select>
    <label>Beschreibung (optional)</label><textarea id="rm" rows="4" placeholder="z. B. ab Minute 12 ist der Ton versetzt"></textarea></div>
    <div class="row"><button class="primary" id="rsend">Melden</button><button id="rx">Abbrechen</button></div>`);
  $("#rx", m).onclick = () => m.remove();
  $("#rsend", m).onclick = async () => { await api(`/items/${it.id}/report`, {method: "POST", body: {kind: $("#rk", m).value, message: $("#rm", m).value}}); m.remove(); toast("Danke, der Administrator wurde informiert"); };
}

// "Offline verfügbar": only in the phone/tablet app (the Android app provides the download bridge)
// Downloads per profile: each profile sees what it downloaded on this device, unless the admin shares them
// (Einstellungen › Downloads auf Geräten). Entries from before 1.0.57 have no owner and stay visible to everyone.
function dlVisible(e) {
  // aus einer früheren Datenbank, keinem Titel oder Profil mehr zugeordnet: für niemanden (nur „Alte Downloads entfernen“)
  if (e.orphan || e.unassigned) return false;
  if (window.LATERNA_DL_SHARED || !e.owners || !e.owners.length) return true;
  return !!(LATERNA.user && e.owners.indexOf(LATERNA.user.id) >= 0);
}
function canOffline() { try { return !!(window.LaternaAndroid && LaternaAndroid.offlineAdd); } catch (e) { return false; } }

// "Offline verfügbar" (in the app) and, for the admin, "Offline bereitstellen" (prepare: the copies wait finished on the
// server, so downloading starts right away). Shows and seasons: the whole thing, one season or single episodes.
async function offlineDialog(it, prepare = false) {
  let seasons = [];
  if (it.type === "show") seasons = (it.children || []).filter(c => c.type === "season");
  const multi = it.type === "show" || it.type === "season";
  const q = localStorage.getItem("laterna.offlineq") || "720";
  const total = it.type === "show" ? seasons.reduce((n, s) => n + (s.episode_count || 0), 0) : (it.children || []).length;
  const what = multi ? `<label>Was</label><select id="ow" style="width:100%"><option value="${it.id}">${it.type === "show" ? `Ganze Serie (${total} Folgen)` : `Ganze Staffel${total ? ` (${total} Folgen)` : ""}`}</option>
      ${seasons.map(s => `<option value="${s.id}">${esc(s.title)} (${s.episode_count || 0} Folgen)</option>`).join("")}<option value="pick">Einzelne Folgen auswählen …</option></select>
      <div id="opick" hidden>${seasons.length ? `<select id="os" style="width:100%;margin-top:.5em">${seasons.map(s => `<option value="${s.id}">${esc(s.title)}</option>`).join("")}</select>` : ""}
      <div class="row" style="margin:.5em 0 .2em;gap:.4em"><button class="linkbtn" id="oall">Alle</button><button class="linkbtn" id="onone">Keine</button><span class="hint" id="ocount"></span></div>
      <div id="oeps" class="offeps"></div></div>` : "";
  const m = modal(`<h2>${prepare ? "Offline bereitstellen" : "Offline verfügbar"}: ${esc(it.title)}</h2>
    ${prepare ? `<p>Laterna erstellt die Offline-Kopien schon jetzt auf dem Server (alle Tonspuren, Deutsch zuerst). Wer den Titel später in der App offline speichert, lädt sofort herunter, ohne auf die Umwandlung zu warten. Bereitgestellte Kopien werden nicht automatisch aufgeräumt; entfernen kannst du sie unter Einstellungen › Offline &amp; Downloads.</p>`
      : `<p>Laterna bereitet ${multi ? "die Folgen" : "die Datei"} auf dem Server vor (alle Tonspuren, Deutsch zuerst) und lädt sie dann auf dieses Gerät. Danach kannst du ohne Internet schauen – unter <b>Downloads</b>. Was schon auf dem Server bereitliegt, wird sofort geladen.</p>`}
    <div class="settings">${what}
      <label>Qualität</label><select id="oq" style="width:100%"><option value="720" ${q === "720" ? "selected" : ""}>Handy (720p) – ca. 1 GB pro Stunde</option><option value="1080" ${q === "1080" ? "selected" : ""}>Tablet (1080p) – ca. 2–3 GB pro Stunde</option></select>
      <p class="hint" style="margin:.5em 0 0">Am Handy reicht 720p – auf dem kleinen Bildschirm sieht man kaum einen Unterschied, und es braucht nur halb so viel Speicher. Auf einem Tablet ist 1080p schärfer, wenn genug Speicher frei ist. Bei Zeichentrick und Kinderserien reicht meist auch dort 720p. Es kommt auf die Bildschirmgröße an, nicht darauf, wie neu das Gerät ist.</p></div>
    <div class="row" style="margin-top:1em"><button class="primary" id="ogo">${ICON.download} ${prepare ? "Bereitstellen" : "Herunterladen"}</button>${prepare ? "" : `<button id="olist">Downloads ansehen</button>`}<button id="ox">Abbrechen</button></div>`);
  const picked = new Set();
  const count = () => { const c = $("#ocount", m); if (c) c.textContent = picked.size ? `${picked.size} ausgewählt` : ""; };
  const loadEps = async sid => {
    const box = $("#oeps", m); box.innerHTML = `<p class="hint">Folgen werden geladen …</p>`;
    let eps = [];
    try { eps = await api(`/items?parent_id=${sid}&sort=episode`); eps = Array.isArray(eps) ? eps : (eps.items || []); } catch (e) { box.innerHTML = `<p class="bad">${esc(e.message)}</p>`; return; }
    box.innerHTML = eps.filter(e => e.type === "episode").map(e => `<label class="frow-check"><input type="checkbox" data-ep="${e.id}" ${picked.has(e.id) ? "checked" : ""}> <b>${e.episode_number != null ? "F" + epNum(e) : ""}</b> ${esc(e.title)}</label>`).join("") || `<p class="hint">Keine Folgen.</p>`;
    box.querySelectorAll("[data-ep]").forEach(c => c.onchange = () => { c.checked ? picked.add(+c.dataset.ep) : picked.delete(+c.dataset.ep); count(); });
  };
  const ow = $("#ow", m);
  if (ow) ow.onchange = () => {
    const on = ow.value === "pick"; $("#opick", m).hidden = !on;
    if (on && !$("#oeps", m).innerHTML) loadEps(seasons.length ? $("#os", m).value : it.id);
  };
  const os = $("#os", m); if (os) os.onchange = () => loadEps(os.value);
  const setAll = on => { m.querySelectorAll("[data-ep]").forEach(c => { c.checked = on; on ? picked.add(+c.dataset.ep) : picked.delete(+c.dataset.ep); }); count(); };
  if ($("#oall", m)) { $("#oall", m).onclick = () => setAll(true); $("#onone", m).onclick = () => setAll(false); }
  $("#ox", m).onclick = () => m.remove();
  if ($("#olist", m)) $("#olist", m).onclick = () => { m.remove(); LaternaAndroid.openDownloads(); };
  $("#ogo", m).onclick = async () => {
    const quality = $("#oq", m).value;
    const ids = ow && ow.value === "pick" ? [...picked] : [ow ? +ow.value : it.id];
    if (!ids.length) return toast("Bitte mindestens eine Folge auswählen");
    localStorage.setItem("laterna.offlineq", quality);
    if (prepare) {
      try { const r = await api("/offline/prepare", {method: "POST", body: {ids, quality}}); m.remove();
        toast(r.ready && r.ready === r.total ? `Alle ${r.total} liegen schon bereit` : `${r.total} Kopie${r.total === 1 ? "" : "n"} bereitgestellt${r.ready ? ` (${r.ready} schon fertig)` : ""} – Fortschritt unter Offline & Downloads`); }
      catch (e) { await uiAlert(e.message); }
      return;
    }
    ids.forEach(id => LaternaAndroid.offlineAdd(String(id), quality));
    m.remove();
    toast(ids.length > 1 ? `${ids.length} Folgen werden vorbereitet – den Fortschritt siehst du unter Downloads` : "Wird vorbereitet – den Fortschritt siehst du unter Downloads");
  };
}

async function optimizeDialog(it) {
  const {profiles} = await api("/conversions");
  const m = modal(`<h2>Optimieren: ${esc(it.title)}</h2><p>Laterna wandelt ${["show", "season"].includes(it.type) ? "alle Folgen" : "die Datei"} im Hintergrund in ein MP4 um, das jeder Browser direkt abspielt. Das spart später Rechenleistung beim Abspielen.</p>
    <div class="settings"><label>Profil</label><select id="op" style="width:100%">${Object.entries(profiles).map(([k, l]) => `<option value="${k}" ${k === "tv" ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    <div class="row" style="margin-top:1em"><button class="primary" id="ogo">Optimieren</button><button id="ox">Abbrechen</button></div>`);
  $("#ox", m).onclick = () => m.remove();
  $("#ogo", m).onclick = async () => { try { const r = await api(`/items/${it.id}/optimize`, {method: "POST", body: {profile: $("#op", m).value}}); m.remove(); toast(`${r.queued.length} Konvertierung${r.queued.length === 1 ? "" : "en"} eingereiht`); } catch (e) { await uiAlert(e.message); } };
}

async function policyDialog() {
  const p = await api("/policy");
  const m = modal(`<h2 style="margin-top:0">${esc(p.title)}</h2><p>${esc(p.intro)}</p><ul class="helplist">${p.points.map(([k, v]) => `<li><b>${esc(k)}:</b> ${esc(v)}</li>`).join("")}</ul>
    <p class="muted">${esc(p.footer)}</p><div class="row"><button class="primary" id="polok">${esc(p.accept)}</button><button id="polno">${esc(p.decline)}</button></div>`, "policy");
  $("#polok", m).onclick = async () => { await api("/me/prefs", {method: "PUT", body: {policy_ok: p.version}}).catch(() => {}); LATERNA.prefs.policy_ok = p.version; m.remove(); };
  $("#polno", m).onclick = () => { location.href = "/logout"; };
}

(async () => {
  initTopbar();
  initLiveSearch();
  // the privacy notice once per profile (the TV app shows the same text)
  if (LATERNA.user && !["player", "switch", "wizard", "websetup"].includes(LATERNA.page) && (LATERNA.prefs.policy_ok || 0) < 1) policyDialog().catch(() => {});
  if (LATERNA.page === "home" && LATERNA.prefs.auto_login === false && !sessionStorage.getItem("laterna.picked") && !new URLSearchParams(location.search).get("tab")) {
    sessionStorage.setItem("laterna.picked", "1");
    try { if ((await api("/home/users")).length > 1) { location.href = "/switch"; return; } } catch {}
  }
  if (window.laternaSplashRun) window.laternaSplashRun();  // start screen waits for this decision on the home page
  if (window.SKIN) SKIN.init();  // streaming layouts: own navigation (skins.js)
  loadNav();
  const app = $("#app");
  if (!app || !pages[LATERNA.page]) { if (window.top === window) AudioPlayer.stop(); return; }
  await renderPage();
})();


// ---------------------------------------------------------------- Info: which versions are running
async function showInfo() {
  const [h, a] = await Promise.all([fetch("/api/health").then(r => r.json()).catch(() => ({})), fetch("/api/apps").then(r => r.json()).catch(() => ({}))]);
  const ua = navigator.userAgent, desk = (ua.match(/LaternaDesktop\/([\d.]+)/) || [])[1], droid = (ua.match(/LaternaAndroid\/([\d.]+)/) || [])[1];
  const state = (mine, latest) => !latest ? "" : mine === latest ? ` <span class="ok">· aktuell</span>` : ` <span class="warn">· Update auf ${esc(latest)} verfügbar</span>`;
  const here = desk ? `Desktop-App ${esc(desk)}${state(desk, a.desktop)}` : droid ? `Android-App ${esc(droid)}${state(droid, a.android)}` : "Browser (Weboberfläche, immer auf dem Stand des Servers)";
  const newer = (x, y) => { const p = String(x).split(".").map(Number), q = String(y).split(".").map(Number); for (let i = 0; i < 3; i++) if ((p[i] || 0) !== (q[i] || 0)) return (p[i] || 0) > (q[i] || 0); return false; };
  const outdated = desk ? a.desktop && newer(a.desktop, desk) : droid ? a.android && newer(a.android, droid) : false;
  // newer apps offer the update directly; older ones only check when they start
  const canUpdate = desk ? !!window.laternaDesktop : droid ? !!(window.LaternaAndroid && window.LaternaAndroid.checkUpdate) : false;
  const updateBox = !outdated ? "" : canUpdate ? `<p><button class="primary" id="infoupd">Jetzt aktualisieren</button></p>`
    : `<p class="warn">Diese App-Version kann das Update noch nicht von hier aus starten: ${desk ? "Laterna einmal ganz schließen und neu öffnen, dann erscheint das Update. Oder im Menü <i>Laterna</i> › <i>Nach Updates suchen</i> (unter Windows mit der Alt-Taste einblenden)." : "die App einmal schließen und neu öffnen, dann erscheint das Update."}</p>`;
  // the app in use right now (and its row below) stands out in the accent colour
  const row = (k, v, on) => `<tr${on ? ` style="color:var(--accent2)"` : ""}><th style="text-align:left;padding:.35em 1.2em .35em 0;font-weight:500;color:${on ? "inherit" : "var(--muted)"}">${k}</th><td>${v}</td></tr>`;
  const m = modal(`<h2 style="margin-top:0">Laterna</h2><table>
    ${row("Server", `${esc(h.name || LATERNA.server || "Laterna")} · Version ${esc(h.version || "?")}<span id="infosrvupd"></span>`)}
    ${row("Diese App", here, true)}
    ${row("Desktop-App", (a.desktop ? "neueste Version " + esc(a.desktop) : "–") + `<span data-ghapp="desktop"></span>`, !!desk)}
    ${row("Android-App", (a.android ? "neueste Version " + esc(a.android) : "–") + `<span data-ghapp="android"></span>`, !!droid)}
    ${row("Samsung-TV-App", (a.tizen ? "neueste Version " + esc(a.tizen) : "–") + `<span data-ghapp="tizen"></span>`)}
    </table>${updateBox}<p class="hint" style="margin-top:1em">Apps installieren und aktualisieren: Einstellungen › Apps &amp; Fernseher.</p>
    <p style="text-align:right;margin:0"><button class="primary" id="infook">OK</button></p>`);
  m.querySelector("#infook").onclick = () => m.remove();
  // admins: is there a newer Laterna on GitHub? First the server's stored answer (checked every 6 h), then a fresh look
  if (LATERNA.user && LATERNA.user.is_admin) {
    const srv = u => { const el = m.querySelector("#infosrvupd"); if (!el || !u || !u.latest) return;
      el.innerHTML = u.newer ? ` <span class="warn">· Update auf ${esc(u.latest)} verfügbar</span>${u.url ? ` <a href="${esc(u.url)}" target="_blank" rel="noopener" style="color:var(--accent2)">Änderungen</a>` : ""}<div class="hint">Aktualisieren: <code>docker compose pull &amp;&amp; docker compose up -d</code></div>`
        : ` <span class="ok">· aktuell</span>`;
      // the apps come with the server: a newer app on GitHub arrives with the server update
      m.querySelectorAll("[data-ghapp]").forEach(s => { const gh = u.apps && u.apps[s.dataset.ghapp], have = a[s.dataset.ghapp];
        s.innerHTML = gh && (!have || newer(gh, have)) ? ` <span class="warn">· auf GitHub ${esc(gh)}</span><div class="hint">kommt mit dem Server-Update</div>` : ""; }); };
    api("/system/update").then(u => { srv(u); return api("/system/update?force=1"); }).then(srv).catch(() => {});
  }
  const u = m.querySelector("#infoupd");
  if (u) u.onclick = () => { m.remove(); if (desk) window.laternaDesktop.updateNow(); else window.LaternaAndroid.checkUpdate(); };
}
document.addEventListener("click", e => { const l = e.target.closest && e.target.closest("#infolink"); if (l) { e.preventDefault(); showInfo(); } });

// a newer Laterna on GitHub: admins see it at the Info link in the side bar (and once per session as a short notice);
// the server checks GitHub at most every 6 hours, updating stays manual (docker compose pull)
(async function updateHint() {
  if (window.top !== window || !LATERNA.user || !LATERNA.user.is_admin) return;
  const u = await api("/system/update").catch(() => null);
  if (!u || !u.newer || !u.latest) return;
  const l = document.getElementById("infolink");
  if (l) { l.classList.add("hasupd"); l.title = `Laterna ${u.latest} ist verfügbar (läuft: ${u.current})`; l.insertAdjacentHTML("beforeend", ` <span class="updbadge">⬆ ${esc(u.latest)}</span>`); }
  try { if (sessionStorage.getItem("laterna.updhint") === u.latest) return; sessionStorage.setItem("laterna.updhint", u.latest); } catch (e) { return; }
  toast(`Laterna ${u.latest} ist verfügbar – Details unter Info`);
})();

// Gerät meldet seine echte öffentliche IP (so zeigen auch Geräte hinter einem Proxy ihre externe Adresse)
(function reportClientIP() {
  try { if (!window.LATERNA || !LATERNA.user || sessionStorage.getItem("laterna.cip")) return; } catch (e) { return; }
  fetch("https://api64.ipify.org?format=json", {cache: "no-store"})
    .then(r => r.json())
    .then(d => {
      let internal = null;
      try { internal = window.LATERNA_LOCAL_IP || (window.laternaDesktop && laternaDesktop.localIp) || (window.LaternaAndroid && LaternaAndroid.getLocalIp && LaternaAndroid.getLocalIp()) || null; } catch (e) {}
      if ((d && d.ip) || internal) { try { sessionStorage.setItem("laterna.cip", "1"); } catch (e) {} return api("/me/client-ip", {method: "POST", body: {ip: d && d.ip, internal: internal}}); }
    })
    .catch(() => {});
})();

// Live-Sync: Mediathek-Revision abfragen; ändert sie sich (nach einem Scan), aktualisiert sich der Client selbst.
(function liveSync() {
  try { if (!window.LATERNA || !LATERNA.user) return; } catch (e) { return; }
  // Einrichtungs-Assistenten halten ihren Schritt nur im Speicher: ein Neuladen würde sie auf den Anfang zurücksetzen
  if (["wizard", "websetup"].includes(LATERNA.page)) return;
  let rev = null;
  setInterval(async () => {
    try {
      const d = await api("/library-rev");
      if (rev === null) { rev = d.rev; return; }
      if (d.rev === rev) return;
      rev = d.rev;
      // in der Musik nur den Inhalt neu aufbauen: ein Neuladen würde die laufende Musik unterbrechen
      if (musicCtx) renderPage(true);
      else if (document.visibilityState === "visible") location.reload();
    } catch (e) {}
  }, 20000);
})();

// note shown where an action needs a share that is not connected; "Beheben …" opens the share notice (below)
function shareNote(names) {
  return [...new Set(names)].map(n => `<div class="sharenote">⚠ Die Freigabe <b>„${esc(n)}“</b> ist nicht verbunden – das geht erst wieder, wenn sie behoben ist.<button type="button" data-sharefix="${esc(n)}">Beheben …</button></div>`).join("");
}
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("[data-sharefix]");
  if (b && window.shareFix) window.shareFix(b.dataset.sharefix);
});

// Admins: a network share that should be connected but is not (wrong password, NAS off, connection lost) pops up once -
// with "change access", "connect again" or "hide"; hidden ones stay as a yellow bar at the bottom until fixed.
(function shareAlerts() {
  try { if (!window.LATERNA || !LATERNA.user || !LATERNA.user.is_admin) return; } catch (e) { return; }
  if (["wizard", "websetup"].includes(LATERNA.page)) return;
  const KEY = "laterna.hiddenShareAlerts";
  const hidden = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } };
  const setHidden = h => localStorage.setItem(KEY, JSON.stringify(h));
  let list = [], svcs = [], popped = null, seen = null;
  // what stops working when an outside service fails
  const SVC_USE = {tmdb: "Neue Titel bekommen keine Beschreibungen, Poster und Folgenbilder, „Bilder ändern“ zeigt keine TMDB-Bilder",
    sonarr: "Serien: Bilder und Daten aus Sonarr, Anfragen, fehlende Folgen und das Verschieben auf ein anderes NAS gehen nicht",
    radarr: "Filme: Bilder und Daten aus Radarr, Anfragen und das Verschieben auf ein anderes NAS gehen nicht",
    lidarr: "Musik: Daten aus Lidarr, fehlende Alben und Anfragen gehen nicht", seerr: "Anfragen über Seerr und die Suche nach nicht vorhandenen Titeln gehen nicht",
    whisparr: "Titel aus Whisparr bekommen keine Daten", listenarr: "Hörbücher aus Listenarr bekommen keine Daten"};
  function svcPopup(p) {
    if (popped) return;
    const m = modal(`<h2>⚠ ${esc(p.name)}: ${p.auth ? "Anmeldung abgelehnt" : "nicht erreichbar"}</h2>
      <p>${esc(SVC_USE[p.kind] || "Was diesen Dienst braucht, geht nicht")}.</p><p class="bad shalerr">${esc(p.error)}</p>
      <p class="hint">${p.auth ? (p.kind === "tmdb" ? "Einen neuen Schlüssel (API-Key v3 oder Lesezugriffs-Token) gibt es im eigenen Konto auf themoviedb.org unter Einstellungen › API." : `Den API-Schlüssel findest du in ${esc(p.name)} unter Settings › General › API Key.`)
        : "Läuft der Dienst noch, und stimmt die Adresse? Laterna prüft alle 10 Minuten von selbst."}</p>
      <div class="settings shafix">${p.kind === "tmdb" ? "" : `<label>Adresse</label><input id="sha_url" style="width:100%" autocomplete="off" data-lpignore="true" data-1p-ignore data-form-type="other" placeholder="http://…">`}
        <label>${p.kind === "tmdb" ? "Neuer TMDB-Schlüssel (API-Key v3 oder Lesezugriffs-Token)" : "Neuer API-Schlüssel"}</label><input id="sha_key" type="password" style="width:100%" autocomplete="new-password" data-lpignore="true" data-1p-ignore placeholder="${p.auth ? "hier einfügen" : "leer lassen = unverändert"}"></div>
      <div class="row"><button class="primary" id="sha_save">Speichern &amp; prüfen</button><button id="sha_retry">Erneut prüfen</button><button id="sha_edit" title="Alle Einstellungen der Dienste">Einstellungen …</button><button id="sha_hide" style="margin-left:auto">Ausblenden</button></div>`, "shalert");
    let svc = null;
    if (p.kind !== "tmdb") api("/services").then(d => { svc = (d.services || []).find(x => "svc:" + x.id === p.key); if (svc && m.isConnected) $("#sha_url", m).value = svc.url || ""; }).catch(() => {});
    $("#sha_save", m).onclick = async e => {
      const b = e.target, key = $("#sha_key", m).value.trim(), err = $(".shalerr", m);
      if (p.kind === "tmdb" && !key) { err.textContent = "Bitte den neuen Schlüssel eintragen."; return; }
      b.disabled = true; b.textContent = "Prüfe …";
      try {
        if (p.kind === "tmdb") await api("/settings", {method: "POST", body: {tmdb_api_key: key}});
        else {
          if (!svc) throw new Error("Dienst nicht gefunden – bitte unter Einstellungen bearbeiten");
          const body = {id: svc.id, type: svc.type, name: svc.name, url: $("#sha_url", m).value.trim(), api_key: key || null};
          const t = await api("/services/test", {method: "POST", body});  // only a working key is saved
          if (!t.ok) throw new Error(`${svc.name}: ${t.error}`);
          await api("/services", {method: "POST", body});
        }
        const r = await api("/admin/alerts/recheck", {method: "POST"}), still = (r.services || []).find(x => x.key === p.key);
        if (still) throw new Error(still.error);
        m.remove(); toast(`${p.name} funktioniert wieder`); check();
      } catch (x) { err.textContent = x.message; b.disabled = false; b.textContent = "Speichern & prüfen"; }
    };
    popped = m;
    new MutationObserver((_, o) => { if (!m.isConnected) { popped = null; o.disconnect(); } }).observe(document.body, {childList: true});
    $("#sha_edit", m).onclick = () => { m.remove(); location.href = "/settings#agenten"; };
    $("#sha_hide", m).onclick = () => { const h = hidden(); h[p.key] = 1; setHidden(h); m.remove(); bar(); };
    $("#sha_retry", m).onclick = async e => {
      const b = e.target; b.disabled = true; b.textContent = "Prüfe …";
      try { const r = await api("/admin/alerts/recheck", {method: "POST"}); const still = (r.services || []).find(x => x.key === p.key);
        if (still) { $(".shalerr", m).textContent = still.error; b.disabled = false; b.textContent = "Erneut prüfen"; }
        else { m.remove(); toast(`${p.name} funktioniert wieder`); check(); } }
      catch (err) { $(".shalerr", m).textContent = err.message; b.disabled = false; b.textContent = "Erneut prüfen"; }
    };
  }
  const what = p => p.libraries.length ? `Mediathek${p.libraries.length === 1 ? "" : "en"} ${p.libraries.map(n => `„${esc(n)}“`).join(", ")} ${p.libraries.length === 1 ? "ist" : "sind"} nicht erreichbar` : "ihre Inhalte sind nicht erreichbar";
  async function edit(p) {
    const d = await api("/shares"), s = d.shares.find(x => x.id === p.id);
    if (s) shareDialog(s, check); else location.href = "/settings#netzwerk";
  }
  function popup(p) {
    if (popped) return;
    const m = modal(`<h2>⚠ Freigabe „${esc(p.name)}“ ist nicht verbunden</h2>
      <p>${what(p)}. Neue Titel werden nicht gefunden, Vorhandenes lässt sich nicht abspielen.</p>
      <p class="hint"><code>${esc(p.source)}</code></p><p class="bad shalerr">${esc(p.error)}</p>
      <p class="hint">${p.auth ? "Das sieht nach falschem Benutzer oder Passwort aus – oder der Benutzer hat am Gerät keinen Zugriff mehr auf diese Freigabe. Laterna versucht es mit den alten Daten nur alle 30 Minuten erneut, damit das Gerät die Adresse nicht sperrt."
        : "Laterna versucht alle 2 Minuten selbst, die Verbindung wiederherzustellen."}</p>
      <div class="row"><button class="primary" id="sha_edit">${p.auth ? "Benutzer / Passwort ändern …" : "Adresse / Zugang ändern …"}</button><button id="sha_retry">Erneut verbinden</button><button id="sha_hide" style="margin-left:auto">Ausblenden</button></div>`, "shalert");
    popped = m;
    new MutationObserver((_, o) => { if (!m.isConnected) { popped = null; o.disconnect(); } }).observe(document.body, {childList: true});
    $("#sha_edit", m).onclick = () => { m.remove(); edit(p); };
    $("#sha_hide", m).onclick = () => { const h = hidden(); h[p.id] = 1; setHidden(h); m.remove(); bar(); };
    $("#sha_retry", m).onclick = async e => {
      const b = e.target; b.disabled = true; b.textContent = "Verbinde …";
      try { await api(`/shares/${p.id}/mount`, {method: "POST"}); m.remove(); toast(`„${p.name}“ ist wieder verbunden`); check(); }
      catch (err) { $(".shalerr", m).textContent = err.message; b.disabled = false; b.textContent = "Erneut verbinden"; }
    };
  }
  function bar() {
    const h = hidden(), off = list.filter(p => h[p.id]), offSvc = svcs.filter(p => h[p.key]);
    let el = document.getElementById("shalertbar");
    if (!off.length && !offSvc.length) { if (el) el.remove(); document.body.classList.remove("hasshalert"); document.documentElement.style.removeProperty("--shabar"); return; }
    if (!el) { el = document.createElement("div"); el.id = "shalertbar"; document.body.appendChild(el); }
    document.body.classList.add("hasshalert");
    // one line when there are several (the page stays usable, e.g. the settings menu); a click shows all of them
    const n = off.length + offSvc.length, open = n === 1 || sessionStorage.getItem("laterna.shabarOpen") === "1";
    const names = [...off.map(p => `Freigabe „${esc(p.name)}“`), ...offSvc.map(p => esc(p.name))].join(", ");
    el.classList.toggle("multi", n > 1);
    el.innerHTML = (n > 1 ? `<div class="shaline shahead">⚠ <b>${n} Probleme:</b> <span class="shanames">${names}</span><button data-shatoggle="1">${open ? "Weniger ▾" : "Anzeigen ▴"}</button></div>` : "")
      + (!open ? "" : off.map(p => `<div class="shaline">⚠ <b>Freigabe „${esc(p.name)}“ nicht verbunden</b> – ${what(p)}.<button data-sha="${p.id}">Beheben …</button></div>`).join("")
      + offSvc.map(p => `<div class="shaline">⚠ <b>${esc(p.name)}: ${p.auth ? "Anmeldung abgelehnt" : "nicht erreichbar"}</b> – ${esc(SVC_USE[p.kind] || "was diesen Dienst braucht, geht nicht")}.<button data-shs="${esc(p.key)}">Beheben …</button></div>`).join(""));
    const t = el.querySelector("[data-shatoggle]");
    if (t) t.onclick = () => { sessionStorage.setItem("laterna.shabarOpen", open ? "0" : "1"); bar(); };
    document.documentElement.style.setProperty("--shabar", el.offsetHeight + "px");  // the page keeps this much room
    el.querySelectorAll("[data-sha]").forEach(b => b.onclick = () => popup(list.find(p => p.id === +b.dataset.sha)));
    el.querySelectorAll("[data-shs]").forEach(b => b.onclick = () => svcPopup(svcs.find(p => p.key === b.dataset.shs)));
  }
  window.shareFix = async name => {
    await check(true);
    const p = list.find(x => x.name === name) || list[0];
    if (p) popup(p); else location.href = "/settings#netzwerk";
  };
  async function check(silent) {
    let a;
    try { a = await api("/admin/alerts"); list = a.shares || []; svcs = a.services || []; } catch (e) { return; }
    if (a.pending) setTimeout(() => check(silent), 4000);  // the server is still doing its first check after a start
    const now = [...list.map(p => String(p.id)), ...svcs.map(p => p.key)].sort().join(",");
    if (seen !== null && now !== seen) {  // a share broke or is back: pages that grey out buttons show the new state
      window.dispatchEvent(new CustomEvent("laterna:shares", {detail: list}));
      if (LATERNA.page !== "settings" && document.querySelector(".sharenote") && document.visibilityState === "visible") location.reload();
    }
    seen = now;
    const h = hidden(); let changed = false;
    for (const id of Object.keys(h)) if (!list.some(p => String(p.id) === id) && !svcs.some(p => p.key === id)) { delete h[id]; changed = true; }  // fixed: next time it pops up again
    if (changed) setHidden(h);
    bar();
    const fresh = list.find(p => !h[p.id]), freshSvc = svcs.find(p => !h[p.key]);
    if (!silent && LATERNA.page !== "player") { if (fresh) popup(fresh); else if (freshSvc) svcPopup(freshSvc); }
  }
  setTimeout(check, 800);
  setInterval(check, 30000);
  window.addEventListener("laterna:alerts", () => check());  // settings saved a key: show the new state at once
})();

// horizontal rows (.hscroll): arrow buttons instead of a scrollbar; wraps rows whenever a page renders them
(function () {
  function enhance() {
    document.querySelectorAll(".hscroll:not([data-arrows])").forEach(sc => {
      sc.dataset.arrows = "1";
      const wrap = document.createElement("div");
      wrap.className = "hrow";
      sc.parentNode.insertBefore(wrap, sc);
      wrap.appendChild(sc);
      const btn = (dir, label, sym) => {
        const b = document.createElement("button");
        b.type = "button"; b.className = "harrow " + dir; b.setAttribute("aria-label", label); b.textContent = sym;
        b.onclick = () => sc.scrollBy({left: (dir === "l" ? -1 : 1) * sc.clientWidth * 0.9, behavior: "smooth"});
        wrap.appendChild(b);
        return b;
      };
      const l = btn("l", "Zurück", "‹"), r = btn("r", "Weiter", "›");
      const update = () => { l.hidden = sc.scrollLeft <= 4; r.hidden = sc.scrollLeft + sc.clientWidth >= sc.scrollWidth - 4; };
      sc.addEventListener("scroll", update, {passive: true});
      if (window.ResizeObserver) new ResizeObserver(update).observe(sc);
      update();
    });
  }
  new MutationObserver(enhance).observe(document.body, {childList: true, subtree: true});
  enhance();
})();

// "Abspielen" starts right away: the player opens as a full-screen frame over this page. The click here is the user
// gesture the browser's autoplay rule asks for - a new page /play/... would need a second click on its play button.
(() => {
  let frame = null, backUrl = null, backTo = null;  // backTo: the series page an episode returns to (player.js "back" message)
  function open(href) {
    if (frame) return;
    backUrl = location.pathname + location.search; backTo = null;
    frame = document.createElement("iframe");
    frame.className = "playerframe"; frame.src = href; frame.title = "Player";
    frame.allow = "autoplay; fullscreen; picture-in-picture"; frame.allowFullscreen = true;
    frame.addEventListener("load", () => { try { frame.contentWindow.focus(); } catch (e) {} });
    document.body.appendChild(frame); document.body.classList.add("playeropen");
    history.pushState({laternaPlayer: true}, "", href);
  }
  function close(href) {
    if (!frame) return;
    if (!href || href === backUrl) { history.back(); return; }   // popstate below removes the frame and refreshes
    frame.remove(); frame = null; location.replace(href);
  }
  document.addEventListener("click", e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest('a[href^="/play/"]');
    if (!a || a.target === "_blank") return;
    e.preventDefault(); open(a.getAttribute("href"));
  });
  window.addEventListener("message", e => {
    if (e.origin !== location.origin || !frame || e.source !== frame.contentWindow || !e.data) return;
    if (e.data.laterna === "close") close(e.data.href);
    else if (e.data.laterna === "back") backTo = e.data.href || null;
    else if (e.data.laterna === "url" && e.data.href) history.replaceState({laternaPlayer: true}, "", e.data.href);  // next episode
  });
  // browser back while playing: close the player, reload the page so "Fortsetzen"/progress is current
  // with an episode (setting "Zurück nach einer Folge" = Zur Serie) the back key leads to its series page instead
  window.addEventListener("popstate", () => { if (frame) { frame.remove(); frame = null; const to = backTo; backTo = null; if (to && to !== location.pathname) location.replace(to); else location.reload(); } });
})();

// streaming layouts: the bar on top is see-through over the banner and turns solid once the page scrolls
(function () {
  const upd = () => document.body.classList.toggle("scrolled", window.scrollY > 40);
  window.addEventListener("scroll", upd, {passive: true}); upd();
})();

// Bildschirmschoner (screensaver.js): lanterns after the household's idle time, never under a running player or video
(() => {
  if (!window.LaternaScreensaver || window.top !== window || /^\/play\//.test(location.pathname) || !window.LATERNA || !LATERNA.user) return;
  LaternaScreensaver.init({
    fetchMinutes: cb => api("/screensaver").then(r => cb({minutes: r.minutes, style: r.style})).catch(() => {}),
    fetchArt: cb => api("/screensaver/art?n=40").then(r => cb(r.items)).catch(() => cb([])),
    busy: () => !!document.querySelector(".playerframe, .mvprogmodal, .mvwait") || [...document.querySelectorAll("video,audio")].some(m => !m.paused && !m.ended),
  });
})();
