"""Desktop app (Windows/macOS/Linux): the server hosts the installers and tells the app about updates."""
import json
import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse

from .. import config, db

router = APIRouter(tags=["desktop"])
DESKTOP_DIR = config.CONFIG_DIR / "desktop"
LABELS = {"android": "Android (Handy, Tablet, Android TV, Fire TV)", "windows-x64": "Windows (64 Bit)", "mac-arm64": "macOS (Apple Silicon, M1 und neuer)",
          "mac-x64": "macOS (Intel)", "linux-x64": "Linux (AppImage, 64 Bit)"}


def _read(name: str) -> dict:
    try:
        return json.loads((DESKTOP_DIR / name).read_text())
    except (OSError, ValueError):
        return {}


def _manifest() -> dict:
    # latest.json = desktop build, android.json = Android build (built separately)
    m, a = _read("latest.json"), _read("android.json")
    files = []
    for f in m.get("files", []) + a.get("files", []):
        p = DESKTOP_DIR / f["name"]
        if p.is_file():
            files.append({"platform": f["platform"], "label": LABELS.get(f["platform"], f["platform"]), "name": f["name"],
                          "size": p.stat().st_size, "url": f"/download/desktop/{f['name']}"})
    return {"version": m.get("version"), "built": m.get("built"), "android_version": a.get("version"), "files": files,
            "public_url": (db.get_setting("public_url") or "").rstrip("/") or None}


# Public on purpose: the installers contain no secrets, and the app checks for updates before anyone is logged in
@router.get("/api/desktop")
def api_desktop():
    return _manifest()


@router.get("/api/apps")
def api_apps():
    """Current versions of all Laterna apps, so each app can tell whether it is out of date."""
    from .. import tizen
    m = _manifest()
    android = next((f for f in m["files"] if f["platform"] == "android"), None)
    return {"tizen": tizen.TVAPP_VERSION, "tizen_shell": tizen.TVSHELL_VERSION, "tizen_code": tizen.code_version(), "desktop": m["version"],
            "android": m.get("android_version") if android else None, "android_url": android["url"] if android else None}


@router.get("/download/desktop/{name}", include_in_schema=False)
def download(name: str):
    f = next((f for f in _manifest()["files"] if f["name"] == name), None)
    if not f:
        raise HTTPException(404, "Datei nicht gefunden")
    media = "application/vnd.android.package-archive" if f["name"].endswith(".apk") else "application/octet-stream"
    return FileResponse(DESKTOP_DIR / f["name"], filename=f["name"], media_type=media)


@router.get("/api/apps/qr")
def api_apps_qr(target: str, request: Request):
    """QR code for phones: the Android download or the web interface (iPhone/iPad home screen)."""
    import segno
    base = _base(request)
    url = base + ("/apk" if target == "apk" else "/")
    return {"url": url, "svg": segno.make(url, error="m").svg_data_uri(scale=6, border=2, dark="#111", light="#fff")}


# Short address to type into the "Downloader" app on Android TV / Fire TV
@router.get("/apk", include_in_schema=False)
def apk_short():
    from fastapi.responses import RedirectResponse
    f = next((f for f in _manifest()["files"] if f["platform"] == "android"), None)
    if not f:
        raise HTTPException(404, "Die Android-App ist auf diesem Server noch nicht bereitgestellt")
    return RedirectResponse(f["url"], status_code=302)


# ---------------------------------------------------------------- one-line installers
# Downloaded by PowerShell/curl instead of the browser, the installer carries no "downloaded from the internet" mark,
# so Windows SmartScreen and macOS Gatekeeper do not stop it. The scripts also preset this server in the app.

def _base(request: Request) -> str:
    # The public address works inside and outside the home network, so the installed app does not depend on where it was set up
    base = (db.get_setting("public_url") or str(request.base_url)).rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", base):  # the value ends up inside a script
        raise HTTPException(400, "Ungültige Serveradresse")
    return base


def _file(platform: str) -> dict:
    f = next((f for f in _manifest()["files"] if f["platform"] == platform), None)
    if not f:
        raise HTTPException(404, "Die Desktop-App ist auf diesem Server noch nicht bereitgestellt")
    return f


@router.get("/desktop/install.ps1", include_in_schema=False)
def install_ps1(request: Request):
    base, f = _base(request), _file("windows-x64")
    script = f"""$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Write-Host ''
Write-Host '  Laterna Desktop wird installiert ...' -ForegroundColor Cyan
$setup = Join-Path $env:TEMP '{f["name"]}'
Invoke-WebRequest -UseBasicParsing -Uri '{base}{f["url"]}' -OutFile $setup
$cfgDir = Join-Path $env:APPDATA 'Laterna'
$cfg = Join-Path $cfgDir 'config.json'
if (-not (Test-Path $cfg)) {{
  New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
  [IO.File]::WriteAllText($cfg, '{{"server": "{base}"}}')
}}
Get-Process -Name 'Laterna' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Process -FilePath $setup -ArgumentList '/S' -Wait
Remove-Item $setup -ErrorAction SilentlyContinue
$exe = Join-Path $env:LOCALAPPDATA 'Programs\\Laterna\\Laterna.exe'
if (Test-Path $exe) {{
  Write-Host '  Fertig. Laterna startet, eine Verknuepfung liegt auf dem Desktop und im Startmenue.' -ForegroundColor Green
  Start-Process $exe
}} else {{
  Write-Host '  Installation abgeschlossen. Laterna im Startmenue starten.' -ForegroundColor Green
}}
"""
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")


@router.get("/desktop/install.sh", include_in_schema=False)
def install_sh(request: Request):
    base = _base(request)
    files = {f["platform"]: f for f in _manifest()["files"]}
    if not files:
        raise HTTPException(404, "Die Desktop-App ist auf diesem Server noch nicht bereitgestellt")
    url = lambda k: base + files[k]["url"] if k in files else ""  # noqa: E731
    script = f"""#!/bin/sh
set -e
echo; echo "  Laterna Desktop wird installiert ..."
CFG='{{"server": "{base}"}}'
TMP=$(mktemp -d)
case "$(uname -s)" in
  Darwin)
    if [ "$(uname -m)" = arm64 ]; then URL='{url("mac-arm64")}'; else URL='{url("mac-x64")}'; fi
    curl -fL# "$URL" -o "$TMP/laterna.zip"
    DEST=/Applications; [ -w "$DEST" ] || DEST="$HOME/Applications"; mkdir -p "$DEST"
    pkill -x Laterna 2>/dev/null || true
    rm -rf "$DEST/Laterna.app"
    ditto -x -k "$TMP/laterna.zip" "$DEST"
    D="$HOME/Library/Application Support/Laterna"; mkdir -p "$D"; [ -f "$D/config.json" ] || printf '%s' "$CFG" > "$D/config.json"
    echo "  Fertig: $DEST/Laterna.app"; open "$DEST/Laterna.app" ;;
  Linux)
    URL='{url("linux-x64")}'
    [ -n "$URL" ] || {{ echo "Keine Linux-Version verfügbar"; exit 1; }}
    mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons"
    curl -fL# "$URL" -o "$HOME/.local/bin/Laterna.AppImage"; chmod +x "$HOME/.local/bin/Laterna.AppImage"
    curl -fsL '{base}/static/icon-256.png' -o "$HOME/.local/share/icons/laterna.png" || true
    printf '[Desktop Entry]\\nName=Laterna\\nExec=%s\\nIcon=laterna\\nType=Application\\nCategories=AudioVideo;\\n' "$HOME/.local/bin/Laterna.AppImage" > "$HOME/.local/share/applications/laterna.desktop"
    D="$HOME/.config/Laterna"; mkdir -p "$D"; [ -f "$D/config.json" ] || printf '%s' "$CFG" > "$D/config.json"
    echo "  Fertig: Laterna liegt im Anwendungsmenü."; (nohup "$HOME/.local/bin/Laterna.AppImage" >/dev/null 2>&1 &) ;;
  *) echo "Nicht unterstütztes System"; exit 1 ;;
esac
rm -rf "$TMP"
"""
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")
