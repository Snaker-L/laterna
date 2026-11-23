"""Android- und Desktop-Apps aus dem Release auf den Server bringen, damit jede Installation sie anbieten kann.

- Android: Der Release-Workflow legt die signierte APK samt android.json ins Image (/app/clients). Beim Start kopiert
  install_bundled() sie nach <config>/desktop, wenn sie neuer ist als die vorhandene.
- Desktop: Die Installer sind zu groß fürs Image und hängen am GitHub-Release dieser Server-Version (v<__version__>).
  fetch_release() lädt sie nach <config>/desktop, wenn der Release eine neuere Desktop-Version hat (beim Start und
  alle 6 h). Bei einem privaten Repository braucht das LATERNA_UPDATE_TOKEN.

Ältere Dateien werden nie über neuere geschrieben: ein von Hand gebauter, neuerer Stand bleibt erhalten.
Von dort liefert app/api/desktop.py die Dateien aus, und die Apps auf den Geräten melden das Update selbst."""
import json
import logging
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__, config, setupcheck

log = logging.getLogger("laterna.clients")
BUNDLED = Path(__file__).resolve().parent.parent / "clients"
TARGET = config.CONFIG_DIR / "desktop"
# Datei-Muster je Manifest, damit beim Ersetzen die alten Versionen verschwinden
OLD = {"android.json": ("Laterna-*.apk",), "latest.json": ("Laterna-Setup-*", "Laterna-*-mac-*.zip", "Laterna-*.AppImage")}
INTERVAL = 6 * 3600
_lock = threading.Lock()


def _ver(v) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))) or (0,)


def _rank(m: dict) -> tuple:
    # Android: versionCode entscheidet (so vergleicht auch Android selbst), sonst die Versionsnummer
    return (int(m.get("code") or 0), _ver(m.get("version")))


def _read(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def _complete(m: dict, folder: Path) -> bool:
    return bool(m.get("files")) and all((folder / f["name"]).is_file() for f in m["files"])


def _newer(m: dict, manifest: str) -> bool:
    cur = _read(TARGET / manifest)
    return _rank(m) > _rank(cur) or (_rank(m) == _rank(cur) and not _complete(cur, TARGET))


def _replace(manifest: str, m: dict, staged: Path):
    """Neue Dateien aus staged übernehmen, alte Versionen löschen, Manifest zuletzt schreiben."""
    keep = {f["name"] for f in m["files"]}
    for f in m["files"]:
        shutil.move(str(staged / f["name"]), TARGET / f["name"])
    for pat in OLD[manifest]:
        for old in TARGET.glob(pat):
            if old.name not in keep:
                old.unlink(missing_ok=True)
    tmp = TARGET / (manifest + ".tmp")
    tmp.write_text(json.dumps(m))
    tmp.replace(TARGET / manifest)
    log.info("%s %s bereitgestellt: %s", "Android-App" if manifest == "android.json" else "Desktop-App", m.get("version"),
             ", ".join(sorted(keep)))


def install_bundled():
    m = _read(BUNDLED / "android.json")
    if not _complete(m, BUNDLED) or not _newer(m, "android.json"):
        return
    with _lock:
        TARGET.mkdir(parents=True, exist_ok=True)
        staged = TARGET / ".incoming"
        shutil.rmtree(staged, ignore_errors=True)
        staged.mkdir()
        for f in m["files"]:
            shutil.copyfile(BUNDLED / f["name"], staged / f["name"])
        _replace("android.json", m, staged)
        shutil.rmtree(staged, ignore_errors=True)


class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    # GitHub leitet Asset-Downloads auf einen Speicher-Host um, der den GitHub-Token ablehnt
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.remove_header("Authorization")
        return new


_opener = urllib.request.build_opener(_NoAuthOnRedirect)


def _get(url: str, accept: str, timeout: int = 30):
    headers = {"Accept": accept, "User-Agent": "Laterna"}
    if setupcheck.UPDATE_TOKEN:
        headers["Authorization"] = f"Bearer {setupcheck.UPDATE_TOKEN}"
    return _opener.open(urllib.request.Request(url, headers=headers), timeout=timeout)


def fetch_release():
    if not setupcheck.UPDATE_REPO:
        return
    try:
        with _get(f"https://api.github.com/repos/{setupcheck.UPDATE_REPO}/releases/tags/v{__version__}",
                  "application/vnd.github+json") as r:
            assets = {a["name"]: a["url"] for a in json.loads(r.read()).get("assets", [])}
    except urllib.error.HTTPError as e:
        if e.code != 404:  # 404: kein Release zu dieser Version (eigener Build) oder privates Repo ohne Token
            log.info("Release v%s nicht abrufbar: HTTP %s", __version__, e.code)
        return
    except Exception as e:  # noqa: BLE001
        log.info("Release v%s nicht abrufbar: %s", __version__, e)
        return
    for manifest in ("latest.json", "android.json"):
        if manifest not in assets:
            continue
        try:
            with _get(assets[manifest], "application/octet-stream") as r:
                m = json.loads(r.read())
            if not m.get("files") or not _newer(m, manifest) or any(f["name"] not in assets for f in m["files"]):
                continue
            with _lock:
                TARGET.mkdir(parents=True, exist_ok=True)
                staged = TARGET / ".incoming"
                shutil.rmtree(staged, ignore_errors=True)
                staged.mkdir()
                for f in m["files"]:
                    log.info("Lade %s vom Release v%s", f["name"], __version__)
                    with _get(assets[f["name"]], "application/octet-stream", timeout=120) as r, open(staged / f["name"], "wb") as out:
                        shutil.copyfileobj(r, out, 1 << 20)
                _replace(manifest, m, staged)
                shutil.rmtree(staged, ignore_errors=True)
        except Exception as e:  # noqa: BLE001
            log.warning("App-Dateien aus %s nicht übernommen: %s", manifest, e)
            shutil.rmtree(TARGET / ".incoming", ignore_errors=True)


def loop():
    try:
        install_bundled()
    except Exception:  # noqa: BLE001
        log.exception("Android-App aus dem Image nicht übernommen")
    time.sleep(60)  # erst den Start und den ersten Scan in Ruhe lassen
    while True:
        fetch_release()
        time.sleep(INTERVAL)
