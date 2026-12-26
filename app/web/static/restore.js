// Sicherung wiederherstellen – gemeinsam für die Ersteinrichtung (/setup/restore) und System › Sicherung.
// LaternaRestore.fromFile(file) / .fromTarget(name, target): Passwort (wenn verschlüsselt) → Teile wählen → einspielen →
// Neustart abwarten → neu laden.
(function () {
  "use strict";
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"})[c]);
  const size = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.max(1, Math.round((b || 0) / 1e6)) + " MB";
  async function call(path, body) {
    const r = await fetch("/api/backup" + path, {method: body === undefined ? "GET" : "POST", headers: {"Content-Type": "application/json"}, body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin"});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || `Fehler ${r.status}`);
    return d;
  }
  function box(html) {
    const m = document.createElement("div");
    m.className = "modal picker-modal rstmodal";
    m.innerHTML = `<div class="box">${html}</div>`;
    document.body.appendChild(m);
    return m;
  }
  function upload(file, onProgress) {
    return new Promise((ok, fail) => {
      const x = new XMLHttpRequest();
      x.open("POST", "/api/backup/upload");
      x.withCredentials = true;
      x.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total);
      x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) {}
        x.status < 300 ? ok(d) : fail(new Error(d.detail || `Hochladen fehlgeschlagen (${x.status})`)); };
      x.onerror = () => fail(new Error("Hochladen fehlgeschlagen (Verbindung unterbrochen)"));
      x.send(file);
    });
  }
  async function waitRestart(m) {
    const st = m.querySelector(".rststep");
    // erst warten, bis die Wiederherstellung fertig ist, dann bis Laterna nach dem Neustart wieder antwortet
    for (;;) {
      await new Promise(r => setTimeout(r, 1500));
      let s = null;
      try { s = await call("/status"); } catch (e) { break; }  // Neustart begonnen
      if (s.running) { st.textContent = (s.step || "Wird wiederhergestellt") + (s.total ? ` … ${Math.round(s.done / s.total * 100)} %` : " …"); continue; }
      if (s.error) throw new Error(s.error);
      if (s.action === "restore" && s.finished_at) break;
    }
    st.textContent = "Laterna startet neu …";
    for (let i = 0; i < 120; i++) {
      await new Promise(r => setTimeout(r, 2000));
      try { const r = await fetch("/api/health", {cache: "no-store"}); if (r.ok) { location.href = "/"; return; } } catch (e) {}
    }
    st.textContent = "Laterna antwortet noch nicht – bitte den Container neu starten und die Seite neu laden.";
  }
  async function run(src) {
    // src: {upload, encrypted} oder {name, target, encrypted?}
    let pw = "", man = null;
    const m = box(`<h2>Sicherung wiederherstellen</h2><div class="rstbody"><p class="rststep">Sicherung wird geprüft …</p></div>`);
    const body = m.querySelector(".rstbody");
    const close = () => m.remove();
    const ask = msg => new Promise(res => {
      body.innerHTML = `<p>${esc(msg)}</p><input type="password" id="rstpw" autocomplete="off" placeholder="Passwort der Sicherung" style="width:100%">
        <p class="aerror rsterr" hidden></p><div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="rstok">Weiter</button><button id="rstx">Abbrechen</button></div>`;
      const inp = body.querySelector("#rstpw"); inp.focus();
      body.querySelector("#rstok").onclick = () => res(inp.value);
      inp.onkeydown = e => { if (e.key === "Enter") res(inp.value); };
      body.querySelector("#rstx").onclick = () => res(null);
    });
    try {
      for (let tries = 0; ; tries++) {
        try { man = await call("/inspect", {...src, password: pw}); break; }
        catch (e) {
          if (!/Passwort/.test(e.message)) throw e;
          const v = await ask(tries ? "Falsches Passwort – bitte noch einmal:" : "Diese Sicherung ist mit einem Passwort geschützt.");
          if (v === null) { close(); return; }
          pw = v; body.innerHTML = `<p class="rststep">Sicherung wird geprüft …</p>`;
        }
      }
      const when = new Date(man.created * 1000).toLocaleString("de-AT", {day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit"});
      const parts = Object.entries(man.parts_info || {});
      const onServer = !!document.querySelector(".setmain");
      body.innerHTML = `<p>Sicherung von <b>${esc(man.server_name || "Laterna")}</b> · ${esc(when)} · Laterna ${esc(man.version)}</p>
        <p class="muted">Was soll wiederhergestellt werden?</p>
        <div class="rstparts">${parts.map(([k, l]) => `<label class="chk"><input type="checkbox" data-part="${k}" checked> ${esc(l)}</label>`).join("")}</div>
        ${onServer ? `<p class="hint" style="color:#e8a29b">Die jetzige Datenbank wird dabei ersetzt (eine Kopie davon bleibt als <code>laterna.db.before-restore-…</code> im Konfigurationsordner). Laterna startet danach neu.</p>` : `<p class="hint">Laterna startet danach neu, du meldest dich mit deinem bisherigen Konto an.</p>`}
        ${parts.some(([k]) => k === "settings") && !parts.some(([k]) => k === "library") ? `<p class="hint">Die Sicherung enthält keine Mediathek-Inhalte: Laterna liest die Mediatheken nach dem Neustart neu ein (Gesehen-Status ist dann nicht dabei).</p>` : ""}
        <p class="hint">Liegen die Medien auf dem neuen System unter einem anderen Pfad, danach unter Mediatheken die Ordner anpassen.</p>
        <div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="rstgo">Wiederherstellen</button><button id="rstx">Abbrechen</button></div>`;
      body.querySelectorAll("[data-part=library]").forEach(c => c.onchange = () => { if (c.checked) body.querySelector("[data-part=settings]").checked = true; });
      body.querySelectorAll("[data-part=settings]").forEach(c => c.onchange = () => { const l = body.querySelector("[data-part=library]"); if (!c.checked && l) l.checked = false; });
      await new Promise((res, rej) => {
        body.querySelector("#rstx").onclick = () => { close(); rej(null); };
        body.querySelector("#rstgo").onclick = res;
      });
      const chosen = [...body.querySelectorAll("[data-part]:checked")].map(c => c.dataset.part);
      if (!chosen.length) throw new Error("Nichts ausgewählt");
      body.innerHTML = `<p class="rststep">Wird wiederhergestellt …</p><p class="hint">Bitte das Fenster offen lassen.</p>`;
      await call("/restore", {...src, password: pw, parts: chosen});
      await waitRestart(m);
    } catch (e) {
      if (e === null) return;
      body.innerHTML = `<p class="aerror">${esc(e.message)}</p><div class="row" style="margin-top:1em"><button id="rstx">Schließen</button></div>`;
      body.querySelector("#rstx").onclick = close;
    }
  }
  // Anmeldung bei OneDrive / Google Drive (Code auf der Anbieter-Seite eingeben) oder Dropbox (Link öffnen, Code
  // einfügen). Ergebnis: {flow, account} – flow kommt als "login" ins Ziel, der Server tauscht ihn gegen den Schlüssel.
  // Einmalig beim Anbieter eine App anlegen (solange Laterna keine eigene Kennung eingebaut hat): Schritte + Felder
  const LINK = (u, t) => `<a href="${u}" target="_blank" rel="noopener" style="color:var(--accent)">${t} ↗</a>`;
  const APP_SETUP = {
    onedrive: {fields: [["client_id", "Anwendungs-ID (Client)", "z. B. 1a2b3c4d-…"]], steps: [
      `${LINK("https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade", "Microsoft Entra › App-Registrierungen")} öffnen und mit deinem Microsoft-Konto anmelden (falls verlangt, das kostenlose Konto für Entra/Azure anlegen).`,
      "„Neue Registrierung“: Name <b>Laterna</b>, Kontotyp <b>„Konten in einem beliebigen Organisationsverzeichnis und persönliche Microsoft-Konten“</b>, Umleitungs-URI leer lassen → „Registrieren“.",
      "Links <b>„Authentifizierung“</b> → ganz unten <b>„Öffentliche Clientflows zulassen“ auf „Ja“</b> → „Speichern“.",
      "Links <b>„API-Berechtigungen“</b> → „Berechtigung hinzufügen“ → Microsoft Graph → Delegiert → <b>Files.ReadWrite.AppFolder</b>, <b>offline_access</b>, <b>openid</b>, <b>profile</b> und <b>email</b> anhaken → hinzufügen.",
      "Links <b>„Übersicht“</b>: die <b>Anwendungs-ID (Client)</b> kopieren und unten einfügen."]},
    gdrive: {fields: [["client_id", "Client-ID", "…apps.googleusercontent.com"], ["client_secret", "Clientschlüssel", "GOCSPX-…"]], steps: [
      `${LINK("https://console.cloud.google.com/projectcreate", "Google Cloud Console")} öffnen und ein Projekt <b>Laterna</b> anlegen.`,
      `${LINK("https://console.cloud.google.com/apis/library/drive.googleapis.com", "Google Drive API")} öffnen → <b>„Aktivieren“</b>.`,
      `${LINK("https://console.cloud.google.com/auth/branding", "Google Auth Platform")}: App-Name <b>Laterna</b>, deine E-Mail, Zielgruppe <b>„Extern“</b>. Unter „Zielgruppe“ auf <b>„App veröffentlichen“</b> – sonst muss die Anmeldung alle 7 Tage wiederholt werden.`,
      `${LINK("https://console.cloud.google.com/auth/clients", "Clients")} → „Client erstellen“ → Typ <b>„Fernseher und Geräte mit begrenzter Eingabe“</b> → „Erstellen“.`,
      "<b>Client-ID</b> und <b>Clientschlüssel</b> kopieren und unten einfügen."]},
    dropbox: {fields: [["client_id", "App key", "z. B. a1b2c3d4e5f6g7h"]], steps: [
      `${LINK("https://www.dropbox.com/developers/apps/create", "Dropbox › App erstellen")} öffnen und anmelden.`,
      "<b>„Scoped access“</b> und <b>„App folder“</b> wählen, einen Namen vergeben (muss weltweit eindeutig sein, z. B. „Laterna-Sicherung-Familie“) → „Create app“.",
      "Reiter <b>„Permissions“</b>: <b>files.content.write</b> und <b>files.content.read</b> anhaken → unten „Submit“.",
      "Reiter <b>„Settings“</b>: den <b>App key</b> kopieren und unten einfügen."]},
  };
  function appSetup(provider, label) {
    const a = APP_SETUP[provider];
    return new Promise((ok, fail) => {
      const m = box(`<h2>${esc(label)} einrichten</h2>
        <p class="asub">Damit Laterna in dein ${esc(label)} sichern darf, braucht es einmalig eine eigene „App“ bei ${esc(label)} – das dauert etwa 5 Minuten und ist kostenlos. Danach meldest du dich nur noch an.</p>
        <ol class="clsteps">${a.steps.map(s => `<li>${s}</li>`).join("")}</ol>
        ${a.fields.map(([k, l, ph]) => `<label>${esc(l)}</label><input id="cla_${k}" placeholder="${esc(ph)}" autocomplete="off" style="width:100%">`).join("")}
        <p class="clmsg asub"></p><div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="claok">Weiter zur Anmeldung</button><button id="clax">Abbrechen</button></div>`);
      m.querySelector("#clax").onclick = () => { m.remove(); fail(new Error("Anmeldung abgebrochen")); };
      m.querySelector("#claok").onclick = () => {
        const v = {}; a.fields.forEach(([k]) => v[k] = m.querySelector("#cla_" + k).value.trim());
        const miss = a.fields.find(([k]) => !v[k]);
        if (miss) { m.querySelector(".clmsg").textContent = `Bitte „${miss[1]}“ einfügen`; return; }
        m.remove(); ok(v);
      };
    });
  }
  function cloudLogin(provider, ids) {
    ids = {...(ids || {})};
    return new Promise(async (ok, fail) => {
      if (ids.builtin === false && !ids.client_id) {
        try { Object.assign(ids, await appSetup(provider, ids.label || provider)); } catch (e) { fail(e); return; }
      }
      let s;
      try { s = await call("/login", {provider, client_id: ids.client_id || "", client_secret: ids.client_secret || ""}); } catch (e) { fail(e); return; }
      let stop = false;
      const m = box(s.needs_code
        ? `<h2>Bei ${esc(s.label)} anmelden</h2><p>1. <a href="${esc(s.auth_url)}" target="_blank" rel="noopener" style="color:var(--accent)">Dropbox-Anmeldung öffnen ↗</a>, anmelden und „Zulassen“ wählen.</p>
           <p>2. Den Code, den Dropbox danach anzeigt, hier einfügen:</p><input id="clcode" autocomplete="off" style="width:100%">
           <p class="clmsg asub"></p><div class="row" style="gap:.5em;margin-top:1em"><button class="primary" id="clok">Anmelden</button><button id="clx">Abbrechen</button></div>`
        : `<h2>Bei ${esc(s.label)} anmelden</h2><p>1. <a href="${esc(s.url)}" target="_blank" rel="noopener" style="color:var(--accent)">${esc(s.url.replace(/^https?:\/\//, ""))} ↗</a> öffnen – geht auch am Handy.</p>
           <p>2. Diesen Code eingeben, anmelden und Laterna den Zugriff erlauben:</p><div class="clcode">${esc(s.user_code)}</div>
           <p class="clmsg asub">Warte auf die Anmeldung …</p><div class="row" style="gap:.5em;margin-top:1em"><button id="clx">Abbrechen</button></div>`);
      const msg = m.querySelector(".clmsg");
      const done = r => { stop = true; m.remove(); ok({flow: s.flow, account: r.account || "", client_id: ids.client_id || "", client_secret: ids.client_secret || ""}); };
      m.querySelector("#clx").onclick = () => { stop = true; m.remove(); fail(new Error("Anmeldung abgebrochen")); };
      if (s.needs_code) {
        m.querySelector("#clok").onclick = async () => {
          msg.textContent = "Wird geprüft …";
          try { const r = await call("/login/" + s.flow, {code: m.querySelector("#clcode").value}); if (r.state === "done") done(r); else msg.textContent = r.error || "Bitte den Code einfügen"; }
          catch (e) { msg.textContent = e.message; }
        };
        return;
      }
      while (!stop) {
        await new Promise(r => setTimeout(r, 3000));
        if (stop) return;
        try {
          const r = await call("/login/" + s.flow, {});
          if (r.state === "done") { done(r); return; }
          if (r.state === "error") { msg.textContent = r.error; msg.className = "clmsg aerror"; return; }
          if (r.error) msg.textContent = r.error;
        } catch (e) { msg.textContent = e.message; msg.className = "clmsg aerror"; return; }
      }
    });
  }
  // Vorlagen für gängige Anbieter: [Schlüssel, Name, Adresse (S3: Endpunkt|Region), Hinweis]. GROSS geschriebene Teile ersetzen.
  const PRESETS = {
    webdav: [
      ["", "Eigene Adresse", "", ""],
      ["nextcloud", "Nextcloud / ownCloud", "https://SERVER/remote.php/dav/files/BENUTZER/Laterna", "In Nextcloud unter Einstellungen › Sicherheit ein App-Passwort erstellen und hier als Passwort verwenden."],
      ["synology", "Synology NAS", "https://NAS:5006/Laterna", "Im Paket-Zentrum „WebDAV Server“ installieren und HTTPS einschalten."],
      ["pcloud", "pCloud", "https://ewebdav.pcloud.com/Laterna", "Für Konten mit Speicherort USA: https://webdav.pcloud.com/Laterna"],
      ["koofr", "Koofr", "https://app.koofr.net/dav/Koofr/Laterna", "Bei Koofr unter Einstellungen › Passwörter ein App-Passwort erstellen."],
      ["magenta", "MagentaCLOUD", "https://magentacloud.de/remote.php/webdav/Laterna", "Mit den Zugangsdaten der MagentaCLOUD anmelden."],
      ["gmx", "GMX Cloud", "https://webdav.mc.gmx.net/Laterna", "Benutzer: E-Mail-Adresse oder Kundennummer."],
      ["webde", "WEB.DE Online-Speicher", "https://webdav.smartdrive.web.de/Laterna", "Benutzer: E-Mail-Adresse oder Kundennummer."],
      ["hetzner", "Hetzner Storage Box", "https://BENUTZER.your-storagebox.de/Laterna", "In der Verwaltung der Storage Box „WebDAV“ einschalten."],
    ],
    s3: [
      ["", "Eigener Server (MinIO, Garage …)", "", ""],
      ["aws", "Amazon S3", "https://s3.eu-central-1.amazonaws.com|eu-central-1", "Die Region im Endpunkt und im Feld Region gleich setzen."],
      ["b2", "Backblaze B2", "https://s3.eu-central-003.backblazeb2.com|eu-central-003", "Den Endpunkt zeigt B2 beim Bucket an. Unter Application Keys einen Schlüssel für den Bucket erstellen."],
      ["wasabi", "Wasabi", "https://s3.eu-central-1.wasabisys.com|eu-central-1", ""],
      ["r2", "Cloudflare R2", "https://KONTO-ID.r2.cloudflarestorage.com|auto", "Die Konto-ID steht im Cloudflare-Dashboard bei R2. Dort ein API-Token mit Schreibrecht erstellen."],
      ["hetzner", "Hetzner Object Storage", "https://fsn1.your-objectstorage.com|fsn1", "Standort fsn1, nbg1 oder hel1 – im Endpunkt und bei Region gleich."],
    ],
  };
  const RCLONE_HELP = `Für alle übrigen Anbieter (Mega, Box, iCloud über WebDAV-Brücke u. v. m.): auf dem PC <a href="https://rclone.org/downloads/" target="_blank" rel="noopener" style="color:var(--accent)">rclone herunterladen ↗</a>, „rclone config“ ausführen (meldet dich im Browser an) und den Abschnitt aus rclone.conf hier einfügen – „rclone config file“ zeigt, wo die Datei liegt.`;
  window.LaternaRestore = {
    cloudLogin, PRESETS, RCLONE_HELP,
    async fromFile(file, onProgress) {
      const d = await upload(file, onProgress || (() => {}));
      return run({upload: d.upload});
    },
    fromTarget(name, target) { return run({name, target: target || null}); },
    size,
  };
})();
