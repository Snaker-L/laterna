"""Einrichtungs-Checkliste und Update-Prüfung.

Checkliste: was eine neue Installation noch braucht (Dashboard der Einstellungen), damit niemand etwas vergisst.
Jeder Punkt: key, title, ok, level (required/recommended/optional), text, link (Einstellungsseite).

Updates: fragt die neueste Version auf GitHub ab (Releases von UPDATE_REPO, alle 6 h). Laterna aktualisiert sich nicht
selbst - das würde Zugriff auf den Docker-Socket brauchen -, sondern zeigt Version und Befehl an."""
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__, config, db, ffmpeg, mail, metadata, serverconf, services

log = logging.getLogger("laterna.setupcheck")

# GitHub repository "owner/name" whose releases are the updates; LATERNA_UPDATE_REPO overrides it (own fork),
# LATERNA_UPDATE_REPO= (empty) switches the check off
UPDATE_REPO = os.environ.get("LATERNA_UPDATE_REPO", "Snaker-L/laterna").strip()
# Private repository: a GitHub token with read access (fine-grained: Contents read-only) lets the check see its releases
UPDATE_TOKEN = os.environ.get("LATERNA_UPDATE_TOKEN", "").strip()
UPDATE_CACHE_SECONDS = 6 * 3600
_upd_lock = threading.Lock()
_upd: dict = {"at": 0.0, "data": None}


def _remote_access() -> bool:
    v = db.get_setting("remote_access")
    return config.REMOTE_ACCESS_DEFAULT if v is None else v == "1"


def checklist() -> list[dict]:
    out = []

    def add(key, title, ok, level, text, link):
        out.append({"key": key, "title": title, "ok": bool(ok), "level": level, "text": text, "link": link})

    libs = db.q1("SELECT COUNT(*) c FROM libraries")["c"]
    add("libraries", "Mediathek angelegt", libs > 0, "required",
        f"{libs} Mediathek(en) vorhanden." if libs else "Ohne Mediathek gibt es nichts zu sehen: Ordner mit Filmen, Serien, Musik oder Fotos hinzufügen.",
        "#mediatheken")
    add("tmdb", "TMDB-API-Key eingetragen", metadata.api_key(), "recommended",
        "Poster, Beschreibungen und Besetzung kommen von TMDB." if metadata.api_key() else
        "Ohne Key gibt es keine Poster und Beschreibungen, nur Standbilder aus den Videos. Der Key ist kostenlos: "
        "Konto auf themoviedb.org anlegen › Einstellungen › API.", "#agenten")
    name = (db.get_setting("server_name") or "").strip()
    add("name", "Servername vergeben", name, "recommended",
        f"„{name}“" if name else "Der Name erscheint in den Apps, in Mails und im Netzwerk.", "#allgemein")
    admin = db.q1("SELECT email, totp_enabled FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1") or {}
    add("mail", "E-Mail-Versand eingerichtet", mail.configured(), "recommended",
        "Einladungen und „Passwort vergessen“ funktionieren." if mail.configured() else
        "Nötig für Einladungen und „Passwort vergessen“. Ohne Mailversand kann sich niemand selbst ein neues Passwort setzen.",
        "#email")
    if _remote_access():
        url = (db.get_setting("public_url") or "").strip()
        add("public_url", "Öffentliche Adresse eingetragen", url, "recommended",
            url or "Fernzugriff ist an, aber ohne öffentliche Adresse funktionieren Einladungslinks und Google/Apple-Anmeldung nicht.",
            "#fernzugriff")
        https = url.startswith("https://")
        add("https", "Zugriff von außen über HTTPS", https, "recommended",
            "Passwörter und Anmeldungen sind verschlüsselt." if https else
            "Von außen nur über HTTPS erreichbar machen (Reverse Proxy, z. B. Nginx Proxy Manager oder Caddy), sonst gehen Passwörter unverschlüsselt durchs Internet.",
            "#fernzugriff")
        if https:
            add("secure_cookies", "Anmelde-Cookies nur über HTTPS", serverconf.get("secure_cookies"), "optional",
                "Schützt die Anmeldung zusätzlich, wenn Laterna über HTTPS erreichbar ist.", "#fernzugriff")
    add("2fa", "Zwei-Faktor-Anmeldung für den Administrator", admin.get("totp_enabled"), "optional",
        "Schützt das Admin-Konto, falls das Passwort bekannt wird." + ("" if _remote_access() else " Besonders wichtig mit Fernzugriff."),
        "#konto")
    hw = ffmpeg.HW.selected or "software"
    add("hwaccel", "Hardware-Beschleunigung", hw != "software", "optional",
        f"Transcoding läuft über {hw}." if hw != "software" else
        "Transcoding läuft auf der CPU. Mit Grafikchip (Intel/AMD: /dev/dri in den Container einhängen, NVIDIA: GPU freigeben) geht es schneller und stromsparender.",
        "#transcoder")
    from . import backup as _bk
    add("backup", "Automatische Sicherung", _bk.settings()["auto"], "recommended",
        "Laterna sichert regelmäßig Einstellungen, Benutzer und Gesehen-Status." if _bk.settings()["auto"] else
        "Die Datenbank enthält Benutzer, Fortschritt und Einstellungen: automatische Sicherung einschalten.", "#sicherung")
    svc = services.all_()
    add("services", "Dienste (Sonarr, Radarr …)", svc, "optional",
        ", ".join(s.get("name") or s["type"] for s in svc) if svc else
        "Nur falls vorhanden: Sonarr/Radarr helfen bei der Zuordnung, Lidarr bei Künstlerfotos, Listenarr bei Hörbüchern.",
        "#agenten")
    return out


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def _release_apps(rel: dict) -> dict:
    """App versions in a GitHub release: desktop/android from the release's manifests (latest.json, android.json),
    the Samsung TV app from TVAPP_VERSION in app/tizen.py at the release's tag. Unknown stays None."""
    from . import clients  # noqa: PLC0415 (clients imports this module)
    out = {"desktop": None, "android": None, "tizen": None}
    assets = {a.get("name"): a.get("url") for a in rel.get("assets") or []}
    for key, name in (("desktop", "latest.json"), ("android", "android.json")):
        if assets.get(name):
            try:
                with clients._get(assets[name], "application/octet-stream", timeout=10) as r:
                    out[key] = json.loads(r.read()).get("version")
            except Exception as e:  # noqa: BLE001
                log.info("%s im Release nicht lesbar: %s", name, e)
    tag = rel.get("tag_name")
    if tag:
        try:
            with clients._get(f"https://api.github.com/repos/{UPDATE_REPO}/contents/app/tizen.py?ref={urllib.parse.quote(tag)}",
                              "application/vnd.github.raw", timeout=10) as r:
                m = re.search(r'^TVAPP_VERSION\s*=\s*"([^"]+)"', r.read().decode("utf-8", "replace"), re.M)
            out["tizen"] = m.group(1) if m else None
        except Exception as e:  # noqa: BLE001
            log.info("Version der Samsung-TV-App im Release nicht lesbar: %s", e)
    return out


def update_info(force: bool = False) -> dict:
    """{"current", "latest", "newer", "url", "notes", "repo", "error", "apps"}; latest = None without UPDATE_REPO.
    apps = versions of the Desktop/Android/Samsung TV apps in the latest release (None if unknown)."""
    base = {"current": __version__, "latest": None, "newer": False, "url": None, "notes": None, "repo": UPDATE_REPO or None, "error": None, "apps": None}
    if not UPDATE_REPO:
        return base
    with _upd_lock:
        if not force and _upd["data"] and time.time() - _upd["at"] < UPDATE_CACHE_SECONDS:
            return {**_upd["data"], "current": __version__, "newer": _ver(_upd["data"]["latest"] or "") > _ver(__version__)}
        try:
            headers = {"Accept": "application/vnd.github+json", "User-Agent": "Laterna"}
            if UPDATE_TOKEN:
                headers["Authorization"] = f"Bearer {UPDATE_TOKEN}"
            req = urllib.request.Request(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest", headers=headers)
            with urllib.request.urlopen(req, timeout=10) as r:
                rel = json.loads(r.read())
            latest = (rel.get("tag_name") or "").lstrip("v") or None
            data = {**base, "latest": latest, "url": rel.get("html_url"), "notes": (rel.get("body") or "")[:4000],
                    "newer": bool(latest) and _ver(latest) > _ver(__version__), "apps": _release_apps(rel)}
        except urllib.error.HTTPError as e:
            data = {**base, "error": ("Noch keine veröffentlichte Version auf GitHub (bei einem privaten Repository: LATERNA_UPDATE_TOKEN setzen)"
                                      if e.code == 404 else "GitHub lehnt den Token ab (LATERNA_UPDATE_TOKEN prüfen)" if e.code == 401
                                      else f"GitHub antwortet mit HTTP {e.code}")}
        except Exception as e:  # noqa: BLE001
            log.info("Update-Prüfung fehlgeschlagen: %s", e)
            data = {**base, "error": "GitHub nicht erreichbar"}
        _upd.update(at=time.time(), data=data)
        return data
