// Laterna Desktop: a dedicated window for a Laterna server (Windows, macOS, Linux)
const { app, BrowserWindow, Menu, shell, dialog, ipcMain, net, session } = require("electron");
const path = require("path");
const fs = require("fs");
const dgram = require("dgram");
const http = require("http");
const os = require("os");

const CONFIG = path.join(app.getPath("userData"), "config.json");
let cfg = {};
let win = null;

function loadConfig() {
  try { cfg = JSON.parse(fs.readFileSync(CONFIG, "utf8")); } catch { cfg = {}; }
}
function saveConfig() {
  try { fs.mkdirSync(path.dirname(CONFIG), { recursive: true }); fs.writeFileSync(CONFIG, JSON.stringify(cfg, null, 2)); } catch {}
}

function normalize(url) {
  url = String(url || "").trim();
  if (!url) return "";
  if (!/^https?:\/\//i.test(url)) url = "http://" + url;
  const u = new URL(url);
  if (!/^https?:$/.test(u.protocol)) throw new Error("Nur http:// oder https://");
  return u.origin;
}

function sameServer(url) {
  try { return cfg.server && new URL(url).origin === cfg.server; } catch { return false; }
}

// GET <server>/api/health and check that it really is a Laterna server
function probe(server, timeout = 5000) {
  return new Promise(resolve => {
    let done = false;
    const finish = r => { if (!done) { done = true; resolve(r); } };
    const req = net.request({ url: server + "/api/health", method: "GET" });
    const t = setTimeout(() => { req.abort(); finish({ ok: false, error: "Zeitüberschreitung" }); }, timeout);
    req.on("response", res => {
      let body = "";
      res.on("data", c => { body += c; });
      res.on("end", () => {
        clearTimeout(t);
        try {
          const j = JSON.parse(body);
          if (res.statusCode === 200 && j.ok && (j.app === "laterna" || "ffmpeg" in j)) finish({ ok: true, name: j.name || "", version: j.version || "", id: j.id || server });
          else finish({ ok: false, error: "Das ist kein Laterna-Server" });
        } catch { finish({ ok: false, error: `Antwort HTTP ${res.statusCode}, kein Laterna-Server` }); }
      });
    });
    req.on("error", e => { clearTimeout(t); finish({ ok: false, error: e.message }); });
    req.end();
  });
}

// Find Laterna servers in the LAN. Two ways at once, because either can fail on its own:
// SSDP (only while DLNA is on; Windows firewalls often drop the replies, VPN/Hyper-V adapters swallow the multicast)
// and a direct look at port 8096 in the own subnets.
function lanAddresses() {
  const out = [];
  for (const list of Object.values(os.networkInterfaces())) {
    for (const a of list || []) {
      if (a.family !== "IPv4" || a.internal || !/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(a.address)) continue;
      out.push(a);
    }
  }
  return out.sort((x, y) => x.address.startsWith("172.") - y.address.startsWith("172."));
}

function ssdp(ms) {
  return new Promise(resolve => {
    const found = new Set(), socks = [];
    const msg = Buffer.from(["M-SEARCH * HTTP/1.1", "HOST: 239.255.255.250:1900", 'MAN: "ssdp:discover"', "MX: 2",
      "ST: urn:schemas-upnp-org:device:MediaServer:1", "", ""].join("\r\n"));
    const onMsg = buf => {
      const text = buf.toString();
      if (!/laterna\//i.test(text)) return;
      const loc = /^location:\s*(\S+)/im.exec(text);
      if (loc) try { found.add(new URL(loc[1]).origin); } catch {}
    };
    // One socket per network adapter, so the search goes out on the LAN and not only on the default route
    for (const iface of [{ address: undefined }, ...lanAddresses()]) {
      const sock = dgram.createSocket({ type: "udp4", reuseAddr: true });
      socks.push(sock);
      sock.on("message", onMsg);
      sock.on("error", () => {});
      sock.bind(0, iface.address, () => {
        try { if (iface.address) sock.setMulticastInterface(iface.address); } catch {}
        const send = () => { try { sock.send(msg, 1900, "239.255.255.250"); } catch {} };
        send(); setTimeout(send, 700);
      });
    }
    setTimeout(() => { socks.forEach(s => { try { s.close(); } catch {} }); resolve([...found]); }, ms);
  });
}

function scanSubnets(port, ms, stop = {}) {
  const ips = new Set();
  for (const a of lanAddresses()) {
    const bits = Math.max(22, a.cidr ? +a.cidr.split("/")[1] : 24); // at most 1024 addresses per adapter
    const toInt = ip => ip.split(".").reduce((n, o) => (n * 256) + +o, 0);
    const mask = bits === 32 ? 0xffffffff : (0xffffffff << (32 - bits)) >>> 0;
    const net0 = (toInt(a.address) & mask) >>> 0, size = 2 ** (32 - bits);
    for (let i = 1; i < size - 1; i++) {
      const n = net0 + i;
      ips.add([n >>> 24, (n >>> 16) & 255, (n >>> 8) & 255, n & 255].join("."));
    }
  }
  const list = [...ips].slice(0, 4096), found = [];
  if (stop.done) return Promise.resolve(found);
  let next = 0;
  const one = () => new Promise(done => {
    if (next >= list.length || stop.done) return done(false);
    const ip = list[next++];
    const req = http.get({ host: ip, port, path: "/api/health", timeout: ms, agent: false }, res => {
      let body = "";
      res.on("data", c => { body += c; if (body.length > 4096) req.destroy(); });
      res.on("end", () => { try { if (JSON.parse(body).app === "laterna") found.push(`http://${ip}:${port}`); } catch {} done(true); });
    });
    req.on("timeout", () => req.destroy());
    req.on("error", () => done(true));
  });
  const worker = async () => { while (await one()); };
  return Promise.all(Array.from({ length: 256 }, worker)).then(() => found);
}

async function discover() {
  // SSDP answers within 3 s; the subnet scan only has to finish when SSDP found nothing
  const stop = {};
  const scan = scanSubnets(8096, 500, stop);
  let servers = await ssdp(3000);
  if (servers.length) stop.done = true;
  servers = [...servers, ...(await scan)];
  const byId = new Map();
  for (const server of new Set(servers)) {
    const r = await probe(server, 2500);
    // the same server is often reachable via several addresses (Docker bridges): keep the first, i.e. the home network one
    if (r.ok && !byId.has(r.id)) byId.set(r.id, { server, name: r.name, version: r.version });
  }
  return [...byId.values()];
}

function localPage(name, query) {
  win.loadFile(path.join(__dirname, name), { query: query || {} });
}

function openServer() {
  if (!cfg.server) return localPage("setup.html");
  win.loadURL(cfg.server + "/");
}

function createWindow() {
  const b = cfg.bounds || {};
  win = new BrowserWindow({
    width: b.width || 1400, height: b.height || 900, x: b.x, y: b.y, minWidth: 720, minHeight: 480,
    backgroundColor: "#15151a", title: "Laterna", autoHideMenuBar: true, show: false,
    icon: path.join(__dirname, "icon.png"),
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false,
      autoplayPolicy: "no-user-gesture-required" },  // start sound and trailers may play without a click first
  });
  if (cfg.maximized) win.maximize();
  win.once("ready-to-show", () => win.show());

  const remember = () => {
    if (win.isDestroyed()) return;
    cfg.maximized = win.isMaximized();
    if (!cfg.maximized && !win.isFullScreen()) cfg.bounds = win.getBounds();
    saveConfig();
  };
  win.on("close", remember);
  // Apps often stay open for days: check again whenever the window comes back to the front (at most every 30 min)
  win.on("focus", () => { if (Date.now() - lastCheck > 30 * 60 * 1000) checkUpdate(false); });
  win.on("resize", () => { clearTimeout(win._rt); win._rt = setTimeout(remember, 800); });
  win.on("move", () => { clearTimeout(win._rt); win._rt = setTimeout(remember, 800); });

  const wc = win.webContents;
  wc.setUserAgent(wc.getUserAgent() + " LaternaDesktop/" + app.getVersion());
  // Only the configured server and our own pages open inside the app, everything else goes to the browser
  wc.setWindowOpenHandler(({ url }) => {
    if (sameServer(url)) { wc.loadURL(url); return { action: "deny" }; }
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  wc.on("will-navigate", (e, url) => {
    if (url.startsWith("file:") || sameServer(url)) return;
    e.preventDefault();
    if (/^https?:/i.test(url)) shell.openExternal(url);
  });
  wc.on("did-fail-load", (e, code, desc, url, isMain) => {
    if (!isMain || code === -3 || !sameServer(url)) return; // -3 = aborted (normal on redirects)
    localPage("offline.html", { server: cfg.server, error: desc });
  });
  wc.on("did-finish-load", () => { if (cfg.zoom) wc.setZoomFactor(cfg.zoom); });
  wc.on("zoom-changed", () => { cfg.zoom = wc.getZoomFactor(); saveConfig(); });
  // Mouse back/forward buttons (Windows/Linux)
  win.on("app-command", (e, cmd) => {
    if (cmd === "browser-backward" && wc.navigationHistory.canGoBack()) wc.navigationHistory.goBack();
    if (cmd === "browser-forward" && wc.navigationHistory.canGoForward()) wc.navigationHistory.goForward();
  });
  openServer();
}

function zoom(d) {
  const wc = win.webContents;
  cfg.zoom = d === 0 ? 1 : Math.min(3, Math.max(0.5, Math.round((wc.getZoomFactor() + d) * 10) / 10));
  wc.setZoomFactor(cfg.zoom); saveConfig();
}

function buildMenu() {
  const mac = process.platform === "darwin";
  const tpl = [
    ...(mac ? [{ label: "Laterna", submenu: [{ role: "about", label: "Über Laterna" }, { type: "separator" }, { role: "hide", label: "Laterna ausblenden" }, { role: "hideOthers", label: "Andere ausblenden" }, { type: "separator" }, { role: "quit", label: "Laterna beenden" }] }] : []),
    { label: mac ? "Server" : "Laterna", submenu: [
      { label: "Startseite", accelerator: "CmdOrCtrl+H", click: () => openServer() },
      { label: "Neu laden", accelerator: "CmdOrCtrl+R", click: () => win.webContents.reload() },
      { label: "Server wechseln …", accelerator: "CmdOrCtrl+Shift+S", click: () => localPage("setup.html", { change: "1", current: cfg.server || "" }) },
      { label: "Nach Updates suchen", click: () => checkUpdate(true) },
      { type: "separator" },
      ...(mac ? [] : [{ role: "quit", label: "Beenden" }]),
    ] },
    ...(mac ? [{ label: "Bearbeiten", submenu: [{ role: "undo", label: "Widerrufen" }, { role: "redo", label: "Wiederholen" }, { type: "separator" }, { role: "cut", label: "Ausschneiden" }, { role: "copy", label: "Kopieren" }, { role: "paste", label: "Einsetzen" }, { role: "selectAll", label: "Alles auswählen" }] }] : []),
    { label: "Ansicht", submenu: [
      { label: "Zurück", accelerator: mac ? "Cmd+[" : "Alt+Left", click: () => win.webContents.navigationHistory.canGoBack() && win.webContents.navigationHistory.goBack() },
      { label: "Vorwärts", accelerator: mac ? "Cmd+]" : "Alt+Right", click: () => win.webContents.navigationHistory.canGoForward() && win.webContents.navigationHistory.goForward() },
      { type: "separator" },
      { label: "Vergrößern", accelerator: "CmdOrCtrl+Plus", click: () => zoom(0.1) },
      { label: "Verkleinern", accelerator: "CmdOrCtrl+-", click: () => zoom(-0.1) },
      { label: "Originalgröße", accelerator: "CmdOrCtrl+0", click: () => zoom(0) },
      { type: "separator" },
      { role: "togglefullscreen", label: "Vollbild", accelerator: mac ? "Ctrl+Cmd+F" : "F11" },
      { role: "toggleDevTools", label: "Entwicklerwerkzeuge", accelerator: mac ? "Alt+Cmd+I" : "Ctrl+Shift+I" },
    ] },
    ...(mac ? [{ role: "windowMenu", label: "Fenster" }] : []),
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(tpl));
}

function newer(a, b) {
  const pa = String(a).split(".").map(Number), pb = String(b).split(".").map(Number);
  for (let i = 0; i < 3; i++) { if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0); }
  return false;
}

function platformKey() {
  if (process.platform === "win32") return "windows-x64";
  if (process.platform === "darwin") return "mac-" + (process.arch === "arm64" ? "arm64" : "x64");
  return "linux-x64";
}

// The server hosts the current installers; offer the matching one when it is newer than this app
let lastCheck = 0;
// manual: show "is up to date"; direct: install right away without asking (button "Jetzt aktualisieren")
function checkUpdate(manual, direct) {
  if (!cfg.server) return;
  lastCheck = Date.now();
  const req = net.request(cfg.server + "/api/desktop");
  req.on("response", res => {
    let body = "";
    res.on("data", c => { body += c; });
    res.on("end", async () => {
      let info; try { info = JSON.parse(body); } catch { return; }
      const file = (info.files || []).find(f => f.platform === platformKey());
      if (!info.version || !file || !newer(info.version, app.getVersion())) {
        if (manual) dialog.showMessageBox(win, { type: "info", message: "Laterna ist aktuell", detail: `Version ${app.getVersion()}` });
        return;
      }
      const run = () => installUpdate(cfg.server + file.url, file.name).catch(e => {
        win.setProgressBar(-1);
        dialog.showMessageBox(win, { type: "warning", message: "Update fehlgeschlagen", detail: `${e.message}\n\nDer Download öffnet sich stattdessen im Browser.` });
        shell.openExternal(cfg.server + file.url);
      });
      if (direct) return run();
      const r = await dialog.showMessageBox(win, { type: "info", buttons: ["Jetzt aktualisieren", "Später"], defaultId: 0, cancelId: 1, noLink: true,
        title: "Laterna", message: `Laterna ${info.version} ist verfügbar`, detail: `Installiert ist ${app.getVersion()}. „Jetzt aktualisieren“ lädt das Update, installiert es und startet Laterna neu.` });
      if (r.response === 0) run();
    });
  });
  req.on("error", () => { if (manual) dialog.showMessageBox(win, { type: "warning", message: "Server nicht erreichbar" }); });
  req.end();
}

// Download in the app itself (no browser), install and restart
function download(url, dest) {
  return new Promise((resolve, reject) => {
    const req = net.request(url);
    req.on("response", res => {
      if (res.statusCode !== 200) return reject(new Error(`HTTP ${res.statusCode}`));
      const total = +(res.headers["content-length"] || 0); let got = 0;
      const out = fs.createWriteStream(dest);
      res.on("data", c => { out.write(c); got += c.length; if (total) win.setProgressBar(got / total); });
      res.on("end", () => out.end(() => { win.setProgressBar(-1); resolve(); }));
      res.on("error", reject);
    });
    req.on("error", reject);
    req.end();
  });
}

async function installUpdate(url, name) {
  const { spawn, execFileSync } = require("child_process");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "laterna-update-"));
  const file = path.join(tmp, name);
  await download(url, file);
  if (process.platform === "win32") {
    spawn(file, ["/S", "--force-run"], { detached: true, stdio: "ignore" }).unref();
    app.quit();
  } else if (process.platform === "linux") {
    const target = process.env.APPIMAGE;
    if (!target) throw new Error("Nur die AppImage-Version kann sich selbst aktualisieren");
    fs.copyFileSync(file, target + ".new"); fs.chmodSync(target + ".new", 0o755); fs.renameSync(target + ".new", target);
    app.relaunch({ execPath: target }); app.exit(0);
  } else {
    const bundle = path.resolve(app.getPath("exe"), "../../..");
    execFileSync("ditto", ["-x", "-k", file, tmp]);
    const fresh = path.join(tmp, "Laterna.app");
    const sh = `while kill -0 ${process.pid} 2>/dev/null; do sleep 0.3; done; rm -rf "${bundle}" && mv "${fresh}" "${bundle}" && open "${bundle}"`;
    spawn("/bin/sh", ["-c", sh], { detached: true, stdio: "ignore" }).unref();
    app.quit();
  }
}

ipcMain.handle("laterna:discover", () => discover());
ipcMain.handle("laterna:probe", async (e, url) => {
  let server; try { server = normalize(url); } catch (err) { return { ok: false, error: err.message }; }
  if (!server) return { ok: false, error: "Bitte eine Adresse eingeben" };
  return { ...(await probe(server)), server };
});
ipcMain.handle("laterna:connect", async (e, url) => {
  const server = normalize(url);
  const r = await probe(server);
  if (!r.ok) return r;
  if (cfg.server && cfg.server !== server) await session.defaultSession.clearStorageData({ origin: cfg.server, storages: ["cookies"] });
  cfg.server = server; saveConfig();
  openServer();
  setTimeout(() => checkUpdate(false), 4000);
  return { ok: true };
});
ipcMain.handle("laterna:retry", () => openServer());
// "Jetzt aktualisieren" in the Info dialog of the Laterna web interface; only the configured server may ask
function localIP() {
  try {
    const ifs = os.networkInterfaces();
    for (const name of Object.keys(ifs)) for (const i of ifs[name]) if (i.family === "IPv4" && !i.internal) return i.address;
  } catch (e) {}
  return null;
}
ipcMain.on("laterna:local-ip", e => { e.returnValue = localIP(); });
ipcMain.handle("laterna:update-now", e => { if (sameServer(e.senderFrame.url)) checkUpdate(true, true); });
ipcMain.handle("laterna:info", () => ({ version: app.getVersion(), server: cfg.server || "" }));

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(() => {
    loadConfig();
    buildMenu();
    createWindow();
    setTimeout(() => checkUpdate(false), 6000);
    setInterval(() => checkUpdate(false), 6 * 3600 * 1000); // also for windows that stay open for days
    app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
  });
  app.on("window-all-closed", () => app.quit());
}
