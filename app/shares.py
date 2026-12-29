"""Network shares (SMB/CIFS and NFS) mounted inside the container.

Mounting needs CAP_SYS_ADMIN in the container (compose: cap_add SYS_ADMIN and
security_opt apparmor=unconfined). The app runs unprivileged and calls mount/umount
via sudo (entrypoint.sh writes the sudoers rule). Credentials never appear on a
command line: SMB passwords go into a 0600 credentials file under /config/shares.
"""
import asyncio
import ipaddress
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import config, db

log = logging.getLogger("laterna.shares")

CRED_DIR = config.CONFIG_DIR / "shares"
CAP_SYS_ADMIN_BIT = 21
CAP_DAC_READ_SEARCH_BIT = 2  # mount.cifs needs it inside containers ("Unable to apply new capability set")
DEFAULT_OPTS = {
    "smb": "iocharset=utf8,file_mode=0644,dir_mode=0755,noperm",
    "nfs": "nfsvers=3,nolock,soft,timeo=100,retrans=3",
}
# SMB dialects, newest first. Without "vers=" in a share's options Laterna tries them in this order (the newest the NAS
# speaks wins); SMB 1.0 only when chosen explicitly (insecure, for very old devices).
SMB_VERSIONS = ("3.1.1", "3.0", "2.1", "2.0", "1.0")
SMB_AUTO = ("3.1.1", "3.0", "2.1", "2.0")
# mount.cifs errors that mean "this dialect is not spoken here": try the next older one
SMB_DIALECT_ERR_RE = re.compile(r"error\((95|112|22|5|11)\)|Operation not supported|Host is down|Invalid argument")
PUBLIC_COLS = "id, name, slug, type, host, share, username, domain, read_only, options, enabled, last_error, created_at"
SMB1_HOST_HINT = (" (dieser Docker-Host kann kein SMB 1.0: sein Linux-Kernel ist ohne SMB-1.0-Unterstützung gebaut, z. B. Docker "
                  "Desktop/WSL2 – am Gerät SMB 2 oder 3 einschalten oder Laterna auf einem Linux-Host betreiben, dessen Kernel "
                  "SMB 1.0 erlaubt)")


def smb1_supported() -> bool | None:
    """Whether this host's kernel may mount SMB 1.0 at all. Many kernels are built without it (Docker Desktop/WSL2,
    newer distributions): mount.cifs then only says "Invalid argument". The cifs driver names it among its features
    (ALLOW_INSECURE_LEGACY); None = unknown (driver not loaded yet)."""
    try:
        if Path("/sys/module/cifs/parameters/disable_legacy_dialects").read_text().strip().upper() in ("Y", "1"):
            return False
    except OSError:
        pass
    try:
        text = Path("/proc/fs/cifs/DebugData").read_text(errors="replace")
    except OSError:
        return None
    m = re.search(r"^Features:(.*)$", text, re.M)
    return None if not m else "ALLOW_INSECURE_LEGACY" in m.group(1)


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "share"


def mount_point(share: dict) -> Path:
    return config.MOUNT_ROOT / share["slug"]


MOUNT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def check_mount_name(name: str, share_id: int | None = None) -> str:
    """The folder under MOUNT_ROOT a share is mounted at (chosen when creating, changeable later): lower case letters,
    digits, dot, dash, underscore; not used by another share, and not an existing folder with something in it."""
    name = (name or "").strip()
    if not MOUNT_NAME_RE.match(name):
        raise ValueError("Einbindeordner: nur Kleinbuchstaben, Ziffern, Punkt, Binde- und Unterstrich (z. B. nas-filme)")
    if db.q1("SELECT 1 FROM shares WHERE slug = ? AND id IS NOT ?", (name, share_id)):
        raise ValueError(f"Den Einbindeordner {name} verwendet schon eine andere Freigabe")
    mp = config.MOUNT_ROOT / name
    try:
        busy = mp.exists() and (str(mp) in _mounted_paths() or any(mp.iterdir()))
    except OSError:
        busy = True
    if busy:
        raise ValueError(f"{mp} gibt es schon und ist nicht leer")
    return name


def repath_prefix(old: str, new: str) -> int:
    """Everything Laterna stored below `old` (library folders, titles) now lies below `new` - after the share's mount
    folder changed. Watched state, ratings, pictures hang on the IDs and stay. Returns the number of titles changed."""
    old, new = old.rstrip("/"), new.rstrip("/")
    like = old.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
    n = len(old) + 1
    for table, col in (("libraries", "path"), ("library_folders", "path"), ("items", "folder")):
        db.ex(f"UPDATE {table} SET {col} = ? || substr({col}, ?) WHERE {col} = ? OR {col} LIKE ? ESCAPE '\\'", (new, n, old, like))
    count = db.q1("SELECT COUNT(*) AS c FROM items WHERE path = ? OR path LIKE ? ESCAPE '\\'", (old, like))["c"]
    db.ex("UPDATE items SET path = ? || substr(path, ?) WHERE path = ? OR path LIKE ? ESCAPE '\\'", (new, n, old, like))
    log.info("Pfade %s -> %s umgeschrieben (%d Einträge)", old, new, count)
    return count


def source(share: dict) -> str:
    if share["type"] == "smb":
        return f"//{share['host']}/{share['share'].strip('/')}"
    export = share["share"] if share["share"].startswith("/") else "/" + share["share"]
    return f"{share['host']}:{export}"


# ------------------------------------------------------------------ capability checks

def _cap_bounding_has(bit: int) -> bool:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("CapBnd:"):
                return bool(int(line.split()[1], 16) >> bit & 1)
    except OSError:
        pass
    return False


def _sudo() -> list[str]:
    return [] if os.geteuid() == 0 else ["sudo", "-n"]


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError as e:
        return 127, str(e)
    except subprocess.TimeoutExpired:
        return 124, "Zeitüberschreitung"


def capability() -> dict:
    """What the container can do; shown in the settings UI."""
    cap = _cap_bounding_has(CAP_SYS_ADMIN_BIT)
    cap_dac = _cap_bounding_has(CAP_DAC_READ_SEARCH_BIT)
    # "sudo -n -l <cmd>" exits 0 only when the sudoers rule allows exactly that command without a password
    sudo_ok = os.geteuid() == 0 or _run(["sudo", "-n", "-l", shutil.which("mount") or "/usr/bin/mount"], timeout=10)[0] == 0
    helpers = {"smb": bool(shutil.which("mount.cifs")) and cap_dac, "nfs": bool(shutil.which("mount.nfs"))}
    problems = []
    if not cap:
        problems.append("Container hat kein CAP_SYS_ADMIN (compose: cap_add: [SYS_ADMIN, DAC_READ_SEARCH], security_opt: [apparmor=unconfined])")
    if cap and not cap_dac:
        problems.append("SMB braucht zusätzlich CAP_DAC_READ_SEARCH (compose: cap_add: [SYS_ADMIN, DAC_READ_SEARCH]); NFS geht auch ohne")
    if not sudo_ok:
        problems.append("sudo für mount/umount nicht verfügbar (Entrypoint-Regel fehlt)")
    if not shutil.which("mount.cifs"):
        problems.append("mount.cifs fehlt im Image (cifs-utils)")
    if not helpers["nfs"]:
        problems.append("mount.nfs fehlt im Image (nfs-common)")
    return {"mount_capable": cap and sudo_ok and (helpers["smb"] or helpers["nfs"]), "cap_sys_admin": cap,
            "sudo": sudo_ok, "helpers": helpers, "mount_root": str(config.MOUNT_ROOT), "problems": problems}


# ------------------------------------------------------------------ mount state

def _mounted_paths() -> set[str]:
    out = set()
    try:
        for line in Path("/proc/mounts").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2:
                out.add(parts[1].replace("\\040", " ").replace("\\011", "\t"))
    except OSError:
        pass
    return out


def mounted_smb_version(path: Path) -> str | None:
    """SMB dialect the kernel negotiated for a mounted share ("vers=3.1.1" in /proc/mounts), None if not mounted."""
    try:
        for line in Path("/proc/mounts").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[1].replace("\\040", " ").replace("\\011", "\t") == str(path):
                m = re.search(r"(?:^|,)vers=([0-9.]+)", parts[3])
                return m.group(1) if m else None
    except OSError:
        pass
    return None


def is_mounted(path: Path) -> bool:
    return str(path) in _mounted_paths()


def list_shares() -> list[dict]:
    rows = db.q(f"SELECT {PUBLIC_COLS}, password IS NOT NULL AND password != '' AS has_password FROM shares ORDER BY name")
    mounted = _mounted_paths()
    for s in rows:
        mp = mount_point(s)
        s["mount_point"] = str(mp)
        s["source"] = source(s)
        s["mounted"] = str(mp) in mounted
        s["smb_version"] = smb_version(s) if s["type"] == "smb" else None  # set by hand, None = automatic
        s["smb_active"] = mounted_smb_version(mp) if s["type"] == "smb" and s["mounted"] else None  # negotiated
        s["read_only"] = bool(s["read_only"])
        s["enabled"] = bool(s["enabled"])
        s["has_password"] = bool(s["has_password"])
    return rows


def get(share_id: int) -> dict | None:
    return db.q1("SELECT * FROM shares WHERE id = ?", (share_id,))


def path_available(path: str) -> bool:
    """False when the path lies on a known share that is currently not mounted."""
    p = Path(path)
    for s in db.q("SELECT slug FROM shares"):
        mp = mount_point(s)
        if p == mp or mp in p.parents:
            return is_mounted(mp) and p.is_dir()
    return p.is_dir()


_reach: dict[str, tuple[float, bool]] = {}
_reach_busy: set[str] = set()
REACH_TTL = 60


def path_available_cached(path: str) -> bool:
    """For page views (start page, library list): the last known path_available(), at most REACH_TTL seconds old and
    refreshed in the background. stat() over SMB made every start page wait while the NAS was busy or asleep
    (2026-11-23: 19 s during a scan). The scanner keeps using path_available() itself, it must be exact."""
    hit = _reach.get(path)
    if hit and time.time() - hit[0] < REACH_TTL:
        return hit[1]
    t = None
    if path not in _reach_busy:
        _reach_busy.add(path)

        def run():
            try:
                _reach[path] = (time.time(), path_available(path))
            except Exception:  # noqa: BLE001
                _reach[path] = (time.time(), False)
            finally:
                _reach_busy.discard(path)
        t = threading.Thread(target=run, daemon=True, name="reachable")
        t.start()
    if hit:
        return hit[1]
    if t:
        t.join(0.5)  # first look at this path: a quick answer is fine, a hanging NAS is not waited for
    hit = _reach.get(path)
    return hit[1] if hit else True


# ------------------------------------------------------------------ mount / unmount

def _cred_file(share: dict) -> Path:
    CRED_DIR.mkdir(parents=True, exist_ok=True)
    try:
        CRED_DIR.chmod(0o700)
    except OSError:
        pass
    f = CRED_DIR / f"{share['id']}.cred"
    lines = [f"username={share.get('username') or 'guest'}", f"password={share.get('password') or ''}"]
    if share.get("domain"):
        lines.append(f"domain={share['domain']}")
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return f


def smb_version(share: dict) -> str | None:
    """The SMB version set for a share ("vers=2.1" in its options), None = automatic (newest the NAS speaks)."""
    m = re.search(r"(?:^|,)\s*vers=([0-9.]+)", share.get("options") or "")
    return m.group(1) if m else None


def _options(share: dict, vers: str | None = None) -> str:
    extra = [o.strip() for o in (share.get("options") or "").split(",") if o.strip()]
    if vers:
        extra = [o for o in extra if not o.startswith("vers=")] + [f"vers={vers}"]
    keys = {o.split("=")[0] for o in extra}
    opts = [o for o in DEFAULT_OPTS[share["type"]].split(",") if o.split("=")[0] not in keys]
    if share["type"] == "smb":
        opts.append(f"credentials={_cred_file(share)}")
        if "uid" not in keys:
            opts.append(f"uid={os.getuid()}")
        if "gid" not in keys:
            opts.append(f"gid={os.getgid()}")
    if share.get("read_only", 1) and "rw" not in keys:
        opts.append("ro")
    return ",".join(opts + extra)


def mount(share: dict) -> None:
    """Mount the share or raise RuntimeError with a readable reason."""
    mp = mount_point(share)
    mp.mkdir(parents=True, exist_ok=True)
    if is_mounted(mp):
        return
    fstype = "cifs" if share["type"] == "smb" else "nfs"
    auto = fstype == "cifs" and not smb_version(share)
    for vers in (SMB_AUTO if auto else (None,)):
        cmd = _sudo() + ["mount", "-t", fstype, source(share), str(mp), "-o", _options(share, vers)]
        rc, out = _run(cmd)
        if rc == 0 or not vers or not SMB_DIALECT_ERR_RE.search(out):
            break
        log.info("Freigabe %s: SMB %s geht nicht (%s), versuche die nächstältere", share["name"], vers, out.splitlines()[-1] if out else rc)
    if rc != 0:
        hint = ""
        if "Unable to apply new capability set" in out:
            hint = " (Container braucht cap_add DAC_READ_SEARCH zusätzlich zu SYS_ADMIN)"
        elif "Operation not permitted" in out or "permission denied" in out.lower() and fstype == "nfs":
            hint = " (Hinweis: Container braucht cap_add SYS_ADMIN und apparmor=unconfined, bei NFS zusätzlich die Freigabe für die Host-IP)"
        if "Permission denied" in out and fstype == "cifs":
            hint = " (Benutzername/Passwort oder Freigabename prüfen)"
        if "access denied by server" in out and fstype == "nfs":
            hint = _nfs_denied_hint(share)
        if fstype == "cifs" and SMB_DIALECT_ERR_RE.search(out):
            tried = ", ".join(SMB_AUTO) if auto else smb_version(share)
            if tried == "1.0":
                hint = SMB1_HOST_HINT if smb1_supported() is False else " (SMB 1.0 versucht – Adresse, Freigabename und Anmeldedaten prüfen)"
            elif smb1_supported() is False:
                hint = f" (SMB {tried} versucht – kann das Gerät nur SMB 1.0, geht es hier nicht:{SMB1_HOST_HINT[1:]}"
            else:
                hint = (f" (SMB {tried} versucht – ein älteres Gerät kann vielleicht nur SMB 1.0: in der Freigabe unter "
                        "„SMB-Version“ wählen)")
        raise RuntimeError(f"mount fehlgeschlagen (rc={rc}): {out or 'keine Ausgabe'}{hint}")
    log.info("Freigabe %s eingebunden: %s -> %s", share["name"], source(share), mp)


MOUNT_FIELDS = ("type", "host", "share", "username", "password", "domain", "options")  # a change means mounting anew


def needs_remount_only(share: dict, data: dict) -> bool:
    """True if saving `data` changes nothing about how the share is reached - only its name or "nur lesen"; the
    mount can then stay (an empty password keeps the stored one)."""
    for k in MOUNT_FIELDS:
        v = data.get(k)
        if k == "password" and not v:
            continue
        if v is not None and (v or None) != (share.get(k) or None):
            return False
    return True


def _wants_ro(share: dict) -> bool:
    keys = {o.strip().split("=")[0] for o in (share.get("options") or "").split(",")}
    return "ro" in keys or (bool(share.get("read_only", 1)) and "rw" not in keys)


def set_read_only(share: dict) -> None:
    """Switch a mounted share between read-only and writable in place (mount -o remount,ro|rw): stays mounted, the
    files never disappear. RuntimeError if the kernel refuses - then it has to be mounted anew."""
    mp = mount_point(share)
    want = "ro" if _wants_ro(share) else "rw"
    rc, out = _run(_sudo() + ["mount", "-o", f"remount,{want}", str(mp)])
    if rc != 0:
        raise RuntimeError(f"remount fehlgeschlagen (rc={rc}): {out or 'keine Ausgabe'}")
    if mounted_read_only(mp) is not None and mounted_read_only(mp) != (want == "ro"):
        raise RuntimeError("remount hat den Schreibschutz nicht geändert")
    log.info("Freigabe %s: jetzt %s", share["name"], "nur lesen" if want == "ro" else "beschreibbar")


def mounted_read_only(path: Path) -> bool | None:
    """Whether the mount at `path` is read-only ("ro" in /proc/mounts), None if not mounted."""
    try:
        for line in Path("/proc/mounts").read_text().splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[1].replace("\\040", " ").replace("\\011", "\t") == str(path):
                return "ro" in parts[3].split(",")
    except OSError:
        pass
    return None


def unmount(share: dict, lazy: bool = True) -> None:
    mp = mount_point(share)
    if not is_mounted(mp):
        return
    cmd = _sudo() + ["umount"] + (["-l"] if lazy else []) + [str(mp)]
    rc, out = _run(cmd)
    if rc != 0:
        raise RuntimeError(f"umount fehlgeschlagen (rc={rc}): {out}")
    log.info("Freigabe %s getrennt", share["name"])


def _set_error(share_id: int, err: str | None) -> None:
    old = db.q1("SELECT name, last_error FROM shares WHERE id = ?", (share_id,)) or {}
    if err and err != old.get("last_error"):  # the watchdog retries: only a new error is an event, not every attempt
        from . import events
        events.record("share", f"Freigabe {old.get('name') or share_id}: {err[:160]}")
    db.ex("UPDATE shares SET last_error = ? WHERE id = ?", (err, share_id))


LOST = "Verbindung verloren: die Freigabe ist eingebunden, antwortet aber nicht (Gerät aus, Netzwerk weg oder Zugang geändert)"


def auth_error(err: str | None) -> bool:
    return bool(err) and ("Permission denied" in err or "Benutzername/Passwort" in err or "error(13)" in err)


def _responds(path: Path, timeout: float = 30.0) -> bool:
    """Whether a mounted share still answers: a dead SMB server leaves the mount in place, but every access hangs."""
    box: list[bool] = []

    def look():
        try:
            os.listdir(path)
            box.append(True)
        except OSError as e:
            log.info("Freigabe %s: Prüfung fehlgeschlagen: %s", path, e)
    t0 = time.time()
    t = threading.Thread(target=look, daemon=True, name="share-check")
    t.start()
    t.join(timeout)
    if t.is_alive():
        log.info("Freigabe %s: keine Antwort nach %.0f s", path, time.time() - t0)
    return bool(box)


def problems() -> list[dict]:
    """Shares that should be there but are not: mounting failed or the connection was lost (for the admin notice).
    A share the admin disconnected by hand has no error and is not listed."""
    out = []
    for s in list_shares():
        if s["enabled"] and s["last_error"]:
            out.append({"id": s["id"], "name": s["name"], "source": s["source"], "error": s["last_error"], "mount_point": s["mount_point"],
                        "auth": auth_error(s["last_error"]), "mounted": s["mounted"],
                        "libraries": sorted({l["name"] for l in libraries_using(s)})})
    return out


def broken() -> list[tuple[str, str]]:
    """(mount point, name) of the shares with a problem - cheap, for marking titles and blocking actions."""
    return [(str(mount_point(s)), s["name"]) for s in db.q("SELECT name, slug FROM shares WHERE enabled = 1 AND last_error IS NOT NULL AND last_error != ''")]


def blocked_by(path: str | None, bad: list[tuple[str, str]] | None = None) -> str | None:
    """Name of the share a path lies on if that share is not connected, else None."""
    if not path:
        return None
    for mp, name in (broken() if bad is None else bad):
        if path == mp or path.startswith(mp + "/"):
            return name
    return None


def blocked_message(name: str) -> str:
    return f"Die Freigabe „{name}“ ist nicht verbunden – zuerst unter Netzwerk & Freigaben beheben."


WATCH_EVERY = 120          # seconds between checks
AUTH_RETRY = 30 * 60       # a wrong password is only tried again every half hour: NAS block an address after a few failures
_last_try: dict[int, float] = {}
_misses: dict[int, int] = {}  # checks in a row without an answer: one slow moment (NAS busy with a scan) is no outage
LOST_AFTER = 2


def watch_once() -> None:
    for s in db.q("SELECT * FROM shares WHERE enabled = 1 ORDER BY id"):
        mp = mount_point(s)
        try:
            if is_mounted(mp):
                if not _responds(mp):
                    _misses[s["id"]] = _misses.get(s["id"], 0) + 1
                    if _misses[s["id"]] < LOST_AFTER:
                        log.info("Freigabe %s antwortet gerade nicht, nächste Prüfung entscheidet", s["name"])
                    else:
                        if s["last_error"] != LOST:
                            log.warning("Freigabe %s antwortet nicht mehr", s["name"])
                        _set_error(s["id"], LOST)
                    continue
                _misses.pop(s["id"], None)
                if s["last_error"]:
                    log.info("Freigabe %s wieder erreichbar", s["name"])
                    _set_error(s["id"], None)
            elif s["last_error"]:  # failed before (not disconnected by hand): try again
                wait = AUTH_RETRY if auth_error(s["last_error"]) else WATCH_EVERY
                if time.time() - _last_try.get(s["id"], 0) >= wait:
                    _last_try[s["id"]] = time.time()
                    if try_mount(s) is None:
                        log.info("Freigabe %s wieder eingebunden", s["name"])
        except Exception:  # noqa: BLE001
            log.exception("Freigaben-Überwachung: %s", s["name"])


def watch_loop(stop: threading.Event) -> None:
    for s in db.q("SELECT id FROM shares"):
        _last_try[s["id"]] = time.time()  # mount_all just tried them
    while not stop.wait(WATCH_EVERY):
        watch_once()


def try_mount(share: dict) -> str | None:
    """Mount and record the result; returns the error text or None."""
    try:
        mount(share)
        _set_error(share["id"], None)
        return None
    except RuntimeError as e:
        log.warning("Freigabe %s: %s", share["name"], e)
        _set_error(share["id"], str(e))
        return str(e)


def mount_all() -> None:
    if not db.q1("SELECT 1 FROM shares WHERE enabled = 1"):
        return
    cap = capability()
    if not cap["mount_capable"]:
        log.warning("Netzwerkfreigaben konfiguriert, aber Container kann nicht mounten: %s", "; ".join(cap["problems"]))
    for s in db.q("SELECT * FROM shares WHERE enabled = 1 ORDER BY id"):
        try_mount(s)


def unmount_all() -> None:
    for s in db.q("SELECT * FROM shares"):
        try:
            unmount(s)
        except RuntimeError as e:
            log.warning("%s", e)


# ------------------------------------------------------------------ CRUD

def create(data: dict) -> dict:
    if (data.get("mount_name") or "").strip():
        slug = check_mount_name(data["mount_name"])
    else:
        slug = slugify(data["name"])
        if db.q1("SELECT 1 FROM shares WHERE slug = ?", (slug,)):
            raise ValueError("Eine Freigabe mit diesem Namen existiert bereits")
    share_id = db.ex(
        "INSERT INTO shares(name, slug, type, host, share, username, password, domain, read_only, options, enabled, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,1,?)",
        (data["name"].strip(), slug, data["type"], data["host"].strip(), data["share"].strip(), data.get("username") or None,
         data.get("password") or None, data.get("domain") or None, 1 if data.get("read_only", True) else 0,
         data.get("options") or None, db.now()))
    return get(share_id)


def update(share: dict, data: dict) -> dict:
    fields = {k: data[k] for k in ("name", "host", "share", "username", "domain", "options", "read_only", "type") if k in data and data[k] is not None}
    if data.get("password"):  # empty = keep
        fields["password"] = data["password"]
    if "read_only" in fields:
        fields["read_only"] = 1 if fields["read_only"] else 0
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        db.ex(f"UPDATE shares SET {sets} WHERE id = ?", (*fields.values(), share["id"]))
    return get(share["id"])


def libraries_using(share: dict) -> list[dict]:
    mp = str(mount_point(share))
    return db.q("""SELECT DISTINCT l.id, l.name, f.path FROM libraries l JOIN library_folders f ON f.library_id = l.id
                   WHERE f.path = ? OR f.path LIKE ?""", (mp, mp + "/%"))


def delete(share: dict) -> None:
    try:
        unmount(share)
    except RuntimeError as e:
        log.warning("%s", e)
    db.ex("DELETE FROM shares WHERE id = ?", (share["id"],))
    cred = CRED_DIR / f"{share['id']}.cred"
    if cred.exists():
        cred.unlink()
    mp = mount_point(share)
    try:
        if mp.is_dir() and not is_mounted(mp):
            mp.rmdir()
    except OSError:
        pass


# ------------------------------------------------------------------ folder browser: discovery, share listing, probe mounts

def list_dirs(p: Path) -> list[dict]:
    """Subdirectories of p (hidden ones skipped); raises PermissionError."""
    out = []
    for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
        try:
            if child.is_dir() and not child.name.startswith("."):
                out.append({"name": child.name, "path": str(child)})
        except OSError:
            continue
    return out


def known_hosts() -> list[str]:
    return [r["host"] for r in db.q("SELECT DISTINCT host FROM shares ORDER BY host")]


def _is_default_gateway(ip: str) -> bool:
    """True when ip is this container's default gateway, i.e. the Docker bridge that forwarded the browser."""
    try:
        with open("/proc/net/route") as f:
            for line in f.readlines()[1:]:
                p = line.split()
                if len(p) > 2 and p[1] == "00000000":  # default route; gateway is little-endian hex
                    return socket.inet_ntoa(int(p[2], 16).to_bytes(4, "little")) == ip
    except (OSError, ValueError):
        pass
    return False


def candidate_subnets(client_ip: str | None = None) -> list[str]:
    """/24 networks worth scanning: configured ones, those of known shares, and the browser's own network."""
    nets: list[str] = []
    for raw in [x.strip() for x in config.SCAN_SUBNETS.split(",") if x.strip()]:
        try:
            nets.append(str(ipaddress.ip_network(raw, strict=False)))
        except ValueError:
            log.warning("LATERNA_SCAN_SUBNETS: ungültig: %s", raw)
    if client_ip and _is_default_gateway(client_ip):
        client_ip = None  # browser seen via the Docker bridge (port forwarding): that net has no NAS
    for ip in known_hosts() + ([client_ip] if client_ip else []):
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            try:
                addr = ipaddress.ip_address(socket.gethostbyname(ip))
            except (OSError, ValueError):
                continue
        if addr.version == 4 and addr.is_private and not addr.is_loopback:
            nets.append(str(ipaddress.ip_network(f"{addr}/24", strict=False)))
    return list(dict.fromkeys(nets))


async def _tcp_open(ip: str, port: int, timeout: float, sem: asyncio.Semaphore) -> bool:
    async with sem:
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
            w.close()
            return True
        except (OSError, asyncio.TimeoutError):
            return False


def _netbios_name(ip: str, timeout: float = 1.5) -> str:
    """NetBIOS node status query (UDP 137, like nmblookup -A): the host's unique <00> name."""
    tid = secrets.randbits(16)
    # header (1 question) + encoded wildcard name "*" + type NBSTAT (0x21), class IN
    pkt = (tid.to_bytes(2, "big") + b"\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00"
           + b"\x20CKAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\x00" + b"\x00\x21\x00\x01")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        try:
            s.sendto(pkt, (ip, 137))
            data = s.recv(2048)
        except OSError:
            return ""
    # answer: header(12) + name(34) + type/class/ttl/rdlength(10) -> count byte at 56, then 18-byte entries
    if len(data) < 57 or data[:2] != pkt[:2]:
        return ""
    for k in range(data[56]):
        e = data[57 + 18 * k:57 + 18 * (k + 1)]
        if len(e) == 18 and e[15] == 0x00 and not e[16] & 0x80:  # suffix <00>, not a group name
            return e[:15].decode("latin-1").strip()
    return ""


def _resolve_name(ip: str) -> str:
    """Device name for the network list: reverse DNS (proper casing), else NetBIOS."""
    try:
        name = socket.gethostbyaddr(ip)[0].split(".")[0]
        if name and name != ip:
            return name
    except OSError:
        pass
    return _netbios_name(ip)


async def scan_hosts(subnets: list[str], timeout: float = 0.6) -> list[dict]:
    """TCP connect scan for SMB (445) and NFS (2049) across the given networks."""
    targets = []
    for n in subnets:
        try:
            net = ipaddress.ip_network(n, strict=False)
        except ValueError:
            continue
        if net.num_addresses > 1024:
            log.warning("Netzwerk-Scan: %s zu groß, übersprungen", n)
            continue
        targets.extend(str(h) for h in net.hosts())
    sem = asyncio.Semaphore(256)
    smb = await asyncio.gather(*(_tcp_open(ip, 445, timeout, sem) for ip in targets))
    nfs = await asyncio.gather(*(_tcp_open(ip, 2049, timeout, sem) for ip in targets))
    hits = [{"ip": ip, "smb": s, "nfs": n} for ip, s, n in zip(targets, smb, nfs) if s or n]
    loop = asyncio.get_running_loop()
    names = await asyncio.gather(*(asyncio.wait_for(loop.run_in_executor(None, _resolve_name, h["ip"]), 5) for h in hits),
                                 return_exceptions=True)
    for h, name in zip(hits, names):
        h["name"] = name if isinstance(name, str) else ""
    return hits


class AuthRequired(RuntimeError):
    pass


def _temp_cred(spec: dict) -> Path:
    tmp = dict(spec, id=f"tmp-{secrets.token_hex(6)}", type="smb", _probe=True)
    return _cred_file(tmp)


SMB1_ONLY_RE = re.compile(r"NT_STATUS_CONNECTION_(DISCONNECTED|RESET)|NT_STATUS_INVALID_NETWORK_RESPONSE|protocol negotiation failed|NT_STATUS_NOT_SUPPORTED",
                          re.IGNORECASE)


def list_smb_shares(host: str, username: str | None = None, password: str | None = None, domain: str | None = None) -> list[dict]:
    """Disk shares on host via smbclient -L; AuthRequired when guest access is refused. A device that speaks only SMB 1.0
    (old NAS) refuses smbclient's SMB2+ - then it is asked again with SMB 1.0 and its shares carry "vers": "1.0"."""
    try:
        return _list_smb_shares(host, username, password, domain, smb1=False)
    except RuntimeError as e:
        if isinstance(e, AuthRequired) or not SMB1_ONLY_RE.search(str(e)):
            raise
        try:
            found = _list_smb_shares(host, username, password, domain, smb1=True)
        except AuthRequired:
            raise
        except RuntimeError:
            raise e from None
        log.info("%s spricht nur SMB 1.0", host)
        note = "nur SMB 1.0" + (" – kann dieser Host nicht einbinden" if smb1_supported() is False else "")
        return [{**x, "vers": "1.0", "comment": (x["comment"] + " · " if x["comment"] else "") + note} for x in found]


def _list_smb_shares(host: str, username: str | None, password: str | None, domain: str | None, smb1: bool) -> list[dict]:
    exe = shutil.which("smbclient")
    if not exe:
        raise RuntimeError("smbclient fehlt im Image")
    cred = None
    cmd = [exe, "-L", host, "-g"] + (["-m", "NT1", "--option=client min protocol=NT1"] if smb1 else [])
    if username or password:
        cred = _temp_cred({"username": username, "password": password, "domain": domain})
        cmd += ["-A", str(cred)]
    else:
        cmd += ["-N"]
    try:
        rc, out = _run(cmd, timeout=25)
    finally:
        if cred and cred.exists():
            cred.unlink()
    found = []
    for line in out.splitlines():
        if line.startswith("Disk|"):
            _, name, comment = (line.split("|", 2) + [""])[:3]
            if not name.endswith("$"):
                found.append({"name": name, "comment": comment.strip()})
    if found or (rc == 0 and "NT_STATUS" not in out):
        return found
    if any(k in out for k in ("NT_STATUS_ACCESS_DENIED", "NT_STATUS_LOGON_FAILURE", "NT_STATUS_WRONG_PASSWORD", "NT_STATUS_ACCOUNT")):
        raise AuthRequired("Anmeldung erforderlich" if not username else "Benutzername oder Passwort falsch")
    raise RuntimeError(out.strip().splitlines()[-1] if out.strip() else f"smbclient rc={rc}")


def list_nfs_exports(host: str) -> list[dict]:
    exe = shutil.which("showmount")
    if not exe:
        raise RuntimeError("showmount fehlt im Image (nfs-common)")
    rc, out = _run([exe, "-e", "--no-headers", host], timeout=20)
    if rc != 0:
        raise RuntimeError(out.strip().splitlines()[-1] if out.strip() else f"showmount rc={rc}")
    return _parse_exports(out)


def _parse_exports(out: str) -> list[dict]:
    """showmount -e lines "<path> <clients>": the clients are the LAST word (comma list without spaces), everything
    before is the path - it may hold spaces ("/mnt/pool/vol1/Media - Archiv 192.168.1.50"; until 1.1.1 only
    "/mnt/pool/vol1/Media" was taken, the server then answered "access denied")."""
    exports = []
    for line in out.splitlines():
        line = line.rstrip()
        if not line.startswith("/"):
            continue
        m = re.match(r"^(/.*?)\s+(\S+)$", line)
        path, clients = (m.group(1), m.group(2)) if m else (line, "")
        exports.append({"name": path, "clients": clients, "comment": f"erlaubt: {clients}" if clients else ""})
    return exports


def _nfs_denied_hint(share: dict) -> str:
    """Why an NFS server said "access denied": the export does not exist under this path, or it does not allow us."""
    try:
        exports = list_nfs_exports(share["host"])
    except RuntimeError:
        return " (Hinweis: Exportpfad prüfen und im NAS die IP des Laterna-Hosts für diesen Export freigeben)"
    path = source(share).split(":", 1)[1]
    hit = next((x for x in exports if x["name"].rstrip("/") == path.rstrip("/")), None)
    if not hit:  # NAS web UIs name the export "/nfs/Media - Archiv", showmount the real "/mnt/pool/vol1/Media - Archiv"
        base = path.rstrip("/").rsplit("/", 1)[-1]
        same = [x for x in exports if x["name"].rstrip("/").rsplit("/", 1)[-1] == base]
        hit = same[0] if len(same) == 1 else None
    if not hit:
        near = [x["name"] for x in exports if x["name"].startswith(path)]
        if near:
            return f" (den Export „{path}“ gibt es nicht – gemeint ist wohl „{near[0]}“: Freigabe bearbeiten oder neu auswählen)"
        return f" (den Export „{path}“ gibt es nicht; vorhanden: {', '.join(x['name'] for x in exports) or 'keine'})"
    return (f" (der NAS gibt „{path}“ nur frei für: {hit['clients'] or '?'} – dort die IP des Rechners eintragen, auf dem "
            "Laterna läuft; im Docker-Bridge-Netz ist das die IP des Docker-Hosts)")


# --- probe mounts: temporary read-only mounts for browsing a share before it is saved

PROBE_DIR = ".probe"
PROBE_TTL = 15 * 60
_probes: dict[str, dict] = {}
_probes_lock = threading.Lock()


def _probe_share(token: str, spec: dict) -> dict:
    return {"id": f"probe-{token}", "name": f"probe {token}", "slug": f"{PROBE_DIR}/{token}", "type": spec["type"], "host": spec["host"],
            "share": spec["share"], "username": spec.get("username"), "password": spec.get("password"), "domain": spec.get("domain"),
            "options": spec.get("options"), "read_only": 1, "_probe": True}


def probe_open(spec: dict) -> dict:
    """Mount spec read-only under MOUNT_ROOT/.probe/<token>; returns {token, path}. Raises RuntimeError."""
    probe_sweep()
    token = secrets.token_urlsafe(9)
    share = _probe_share(token, spec)
    mount(share)
    with _probes_lock:
        _probes[token] = {"share": share, "created": time.time()}
    return {"token": token, "path": str(mount_point(share))}


def probe_get(token: str) -> dict | None:
    with _probes_lock:
        p = _probes.get(token)
    return p["share"] if p else None


def probe_close(token: str) -> None:
    with _probes_lock:
        p = _probes.pop(token, None)
    if not p:
        return
    share = p["share"]
    try:
        unmount(share)
    except RuntimeError as e:
        log.warning("Probe %s: %s", token, e)
    cred = CRED_DIR / f"{share['id']}.cred"
    if cred.exists():
        cred.unlink()
    try:
        mount_point(share).rmdir()
    except OSError:
        pass


def probe_sweep(all_: bool = False) -> None:
    """Drop expired probes (or all of them); also unmounts stale probe mounts from a previous run."""
    now = time.time()
    with _probes_lock:
        stale = [t for t, p in _probes.items() if all_ or now - p["created"] > PROBE_TTL]
    for t in stale:
        probe_close(t)
    root = config.MOUNT_ROOT / PROBE_DIR
    if root.is_dir():
        with _probes_lock:
            live = set(_probes)
        for d in root.iterdir():
            if d.name in live:
                continue
            if is_mounted(d):
                rc, out = _run(_sudo() + ["umount", "-l", str(d)])
                if rc != 0:
                    log.warning("Probe-Mount %s: %s", d, out)
                    continue
            try:
                d.rmdir()
            except OSError:
                pass
        for f in CRED_DIR.glob("probe-*.cred") if CRED_DIR.is_dir() else []:
            if f.stem.removeprefix("probe-") not in live:
                f.unlink(missing_ok=True)
        for f in CRED_DIR.glob("tmp-*.cred") if CRED_DIR.is_dir() else []:
            f.unlink(missing_ok=True)


def probe_browse(token: str, rel: str = "") -> dict:
    share = probe_get(token)
    if not share:
        raise KeyError(token)
    root = mount_point(share).resolve()
    target = (root / rel.strip("/")).resolve() if rel.strip("/") else root
    if target != root and root not in target.parents:
        raise PermissionError("Pfad außerhalb der Freigabe")
    if not target.is_dir():
        raise FileNotFoundError(rel)
    rel_now = str(target.relative_to(root)) if target != root else ""
    dirs = [{"name": d["name"], "rel": (rel_now + "/" if rel_now else "") + d["name"]} for d in list_dirs(target)]
    parent = None if not rel_now else (str(Path(rel_now).parent) if Path(rel_now).parent != Path(".") else "")
    return {"token": token, "rel": rel_now, "parent": parent, "dirs": dirs}


def unique_name(base: str, host: str) -> str:
    base = base.strip().strip("/").split("/")[-1] or host
    name = base
    if db.q1("SELECT 1 FROM shares WHERE slug = ?", (slugify(name),)):
        name = f"{base} {host}"
    n = 2
    while db.q1("SELECT 1 FROM shares WHERE slug = ?", (slugify(name),)):
        name = f"{base} {host} {n}"
        n += 1
    return name


def _host_key(host: str) -> str:
    """Compare hosts by address so that 'nas.example.local' and '192.168.1.20' count as the same NAS."""
    h = (host or "").strip().lower()
    try:
        return socket.gethostbyname(h)
    except OSError:
        return h


def _parts(path: str) -> list[str]:
    return [p for p in (path or "").replace("\\", "/").split("/") if p]


def find_covering_share(spec: dict, sub: str = "") -> tuple[dict, str] | None:
    """An existing share that already contains <share>/<sub> on the same host: (share, remaining subpath)."""
    want = _parts(spec["share"]) + _parts(sub)
    host = _host_key(spec["host"])
    best = None
    for s in db.q("SELECT * FROM shares WHERE type = ?", (spec["type"],)):
        have = _parts(s["share"])
        if len(have) <= len(want) and [p.lower() for p in have] == [p.lower() for p in want[:len(have)]] and _host_key(s["host"]) == host:
            if best is None or len(have) > len(_parts(best["share"])):
                best = s
    if not best:
        return None
    return best, "/".join(want[len(_parts(best["share"])):])


def probe_adopt(token: str, name: str | None, subpath: str = "", read_only: bool = True) -> dict:
    """Persist the probed share permanently, mount it and return {share, path} with path = mount point + subpath.
    If the NAS share (or a parent folder of the chosen one) is already set up, that share is reused instead."""
    share = probe_get(token)
    if not share:
        raise KeyError(token)
    sub = subpath.strip("/")
    if ".." in Path(sub).parts:
        raise PermissionError("ungültiger Unterordner")
    covering = find_covering_share(share, sub)
    if covering:
        existing, rest = covering
        probe_close(token)
        if not is_mounted(mount_point(existing)):
            err = try_mount(existing)
            if err:
                raise RuntimeError(err)
        view = next(x for x in list_shares() if x["id"] == existing["id"])
        return {"share": view, "path": str(mount_point(existing) / rest if rest else mount_point(existing)), "reused": True}
    spec = {"name": name or unique_name(share["share"], share["host"]), "type": share["type"], "host": share["host"], "share": share["share"],
            "username": share.get("username"), "password": share.get("password"), "domain": share.get("domain"),
            "options": share.get("options"), "read_only": read_only}
    probe_close(token)
    s = create(spec)
    err = try_mount(s)
    if err:
        raise RuntimeError(err)
    path = mount_point(s) / sub if sub else mount_point(s)
    view = next(x for x in list_shares() if x["id"] == s["id"])
    return {"share": view, "path": str(path)}
