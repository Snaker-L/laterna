"""System › Sicherung: einstellen, sichern, herunterladen, wiederherstellen. Während der Ersteinrichtung (noch kein
Konto) gehen Hochladen, Auflisten und Wiederherstellen auch ohne Anmeldung - dafür gibt es sonst niemanden, der sich
anmelden könnte; sobald ein Konto existiert, nur noch für Admins."""

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .. import auth, backup

router = APIRouter(prefix="/api/backup")


def admin_or_setup(request: Request) -> dict | None:
    if auth.user_count() == 0:
        return None
    u = auth.resolve_user(request)
    if not u or not u.get("is_admin"):
        raise HTTPException(403, "Nur für Admins")
    return u


def _err(e: Exception):
    raise HTTPException(400, str(e))


@router.get("")
def api_backup(user: dict = Depends(auth.admin_user)):
    s = backup.public_settings()
    return {**s, "status": backup.status(), "sizes": backup.estimate(list(backup.PARTS))}


@router.put("")
def api_backup_save(body: dict, user: dict = Depends(auth.admin_user)):
    try:
        return backup.save_settings(body)
    except (ValueError, TypeError) as e:
        _err(e)


class TargetBody(BaseModel):
    target: dict | None = None


@router.post("/test")
def api_backup_test(body: TargetBody, user: dict = Depends(auth.admin_user)):
    try:
        return {"ok": True, "message": backup.test_target(body.target or backup.settings()["target"])}
    except (ValueError, OSError) as e:
        return {"ok": False, "message": str(getattr(e, "strerror", None) or e)}


@router.get("/status")
def api_backup_status(user=Depends(admin_or_setup)):
    return backup.status()


@router.post("/run")
def api_backup_run(user: dict = Depends(auth.admin_user)):
    try:
        return backup.start("backup", backup.run_backup)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.post("/list")
def api_backup_list(body: TargetBody, user=Depends(admin_or_setup)):
    """Sicherungen im Ziel - im Einrichtungsmodus mit dem eingegebenen Ziel, sonst dem gespeicherten."""
    try:
        # Admin mit einem noch nicht gespeicherten Ziel: Geheimnisse aus dem gespeicherten ergänzen
        t = backup.complete_target(body.target, {} if user is None else None) if body.target else backup.settings()["target"]
        items = sorted(backup.target(t).list(), key=lambda x: x["name"], reverse=True)
        return {"items": [{**x, "kind": backup.kind_of(x["name"])} for x in items]}
    except (ValueError, OSError) as e:
        _err(e)


@router.delete("/file/{name}")
def api_backup_delete(name: str, user: dict = Depends(auth.admin_user)):
    if not backup._ours(name):
        raise HTTPException(400, "Ungültiger Name")
    try:
        backup.target().delete(name)
    except (ValueError, OSError) as e:
        _err(e)
    return {"ok": True}


class DownloadBody(BaseModel):
    parts: list[str]
    password: str = ""
    use_saved_password: bool = False


@router.post("/download")
def api_backup_download(body: DownloadBody, user: dict = Depends(auth.admin_user)):
    """Sicherung für den Browser erstellen (läuft im Hintergrund); danach /fetch/<name> holen."""
    pw = backup.password() if body.use_saved_password else body.password
    if pw and len(pw) < 8:
        raise HTTPException(400, "Das Passwort muss mindestens 8 Zeichen haben")
    try:
        return backup.start("download", lambda: {"file": backup.create_archive(body.parts, pw,
                                                    progress=lambda st, d, n: backup._set(step=st, done=d, total=n)).name})
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/fetch/{name}")
def api_backup_fetch(name: str, user: dict = Depends(auth.admin_user)):
    p = backup._work_dir() / name
    if not backup._ours(name) or not p.exists():
        raise HTTPException(404, "Nicht (mehr) vorhanden – bitte neu erstellen")
    return FileResponse(p, media_type="application/octet-stream", filename=name, background=BackgroundTask(lambda: p.unlink(missing_ok=True)))


@router.post("/upload")
async def api_backup_upload(request: Request, user=Depends(admin_or_setup)):
    """Sicherungsdatei hochladen (roher Inhalt im Body, auch mehrere GB - ohne Zwischenspeicher im Arbeitsspeicher)."""
    p = backup.work_file()
    size = 0
    try:
        with open(p, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
                size += len(chunk)
    except Exception:
        p.unlink(missing_ok=True)
        raise
    if size < 22:
        p.unlink(missing_ok=True)
        raise HTTPException(400, "Leere Datei")
    return {"upload": p.name, "size": size, "encrypted": backup.is_encrypted(p)}


class RestoreBody(BaseModel):
    upload: str | None = None   # hochgeladene Datei (Name aus /upload)
    name: str | None = None     # oder eine Sicherung im Ziel
    target: dict | None = None  # Ziel (nur Ersteinrichtung; sonst das gespeicherte)
    password: str = ""
    parts: list[str] | None = None


def _local(body: RestoreBody, user) -> tuple[Path, bool]:
    if body.upload:
        p = backup._work_dir() / os.path.basename(body.upload)
        if not p.exists():
            raise HTTPException(404, "Hochgeladene Datei nicht mehr vorhanden – bitte erneut hochladen")
        return p, False
    if not body.name or not backup._ours(body.name):
        raise HTTPException(400, "Keine Sicherung gewählt")
    return backup._work_dir() / ("get-" + body.name), True


@router.post("/inspect")
def api_backup_inspect(body: RestoreBody, user=Depends(admin_or_setup)):
    p, fetch = _local(body, user)
    try:
        if fetch:
            backup.target(backup.complete_target(body.target, {}) if user is None and body.target else None).get(body.name, p)
        return backup.inspect(p, body.password)
    except (ValueError, OSError) as e:
        _err(e)
    finally:
        if fetch:
            p.unlink(missing_ok=True)


@router.post("/restore")
def api_backup_restore(body: RestoreBody, user=Depends(admin_or_setup)):
    p, fetch = _local(body, user)
    try:
        tgt = backup.complete_target(body.target, {}) if user is None and body.target else None
    except ValueError as e:
        _err(e)

    def go():
        try:
            if fetch:
                backup._set(step="Sicherung wird geholt")
                backup.target(tgt).get(body.name, p)
            r = backup.restore(p, body.password, body.parts)
        finally:
            p.unlink(missing_ok=True)
        backup.restart_soon(3)
        return r
    try:
        return backup.start("restore", go)
    except ValueError as e:
        raise HTTPException(409, str(e))


class LoginBody(BaseModel):
    provider: str
    client_id: str = ""
    client_secret: str = ""


@router.post("/login")
def api_cloud_login(body: LoginBody, user=Depends(admin_or_setup)):
    """Anmeldung bei OneDrive / Google Drive (Gerätecode) oder Dropbox (Link + Code) starten."""
    from .. import cloud
    try:
        return cloud.start_login(body.provider, body.client_id, body.client_secret)
    except ValueError as e:
        _err(e)
    except Exception as e:  # Anbieter nicht erreichbar
        raise HTTPException(502, f"Anmeldeseite nicht erreichbar: {e}")


class LoginPoll(BaseModel):
    code: str = ""


@router.post("/login/{flow}")
def api_cloud_login_poll(flow: str, body: LoginPoll, user=Depends(admin_or_setup)):
    from .. import cloud
    try:
        return cloud.poll_login(flow, body.code)
    except ValueError as e:
        _err(e)
    except Exception as e:
        return {"state": "pending", "error": f"Anbieter gerade nicht erreichbar: {e}"}


@router.get("/cloud")
def api_cloud(user=Depends(admin_or_setup)):
    from .. import cloud
    return {"providers": cloud.available(), "rclone": backup.shutil.which("rclone") is not None}
