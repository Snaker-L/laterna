"""Watch the outside services Laterna relies on (TMDB and everything under "Metadaten & Dienste"): a wrong key or a
service that no longer answers is shown to the admins as a notice (same popup and yellow bar as network shares)."""
from __future__ import annotations

import logging
import threading
import urllib.error
from collections.abc import Callable

import httpx

from . import metadata, services

log = logging.getLogger("laterna.health")

CHECK_EVERY = 10 * 60   # seconds between checks
DOWN_AFTER = 2          # "not reachable" only after two checks in a row (a restart of the service is no outage)

_state: dict[str, dict] = {}    # key -> problem {key, name, kind, error, auth}
_misses: dict[str, int] = {}
_lock = threading.Lock()
checked = threading.Event()     # set after the first check since the start (until then the notice list is not complete)


def _auth_text(name: str) -> str:
    return f"{name} lehnt die Anmeldung ab – der API-Schlüssel ist falsch oder abgelaufen"


def _check_tmdb() -> tuple[bool, str | None]:
    """(auth problem, error) - (False, None) = fine or no key set up."""
    if not metadata.api_key():
        return False, None
    try:
        r = httpx.get(f"{metadata.TMDB}/configuration", params=metadata.tmdb_params(), headers=metadata.tmdb_headers(), timeout=15)
    except httpx.HTTPError as e:
        return False, f"TMDB ist nicht erreichbar ({e})"
    if r.status_code in (401, 403):
        return True, _auth_text("TMDB")
    if r.status_code >= 400:
        return False, f"TMDB antwortet mit Fehler {r.status_code}"
    return False, None


def _check_service(svc: dict) -> tuple[bool, str | None]:
    spec = services.TYPES.get(svc.get("type"), {})
    name = svc.get("name") or spec.get("label") or "Dienst"
    # a path that needs the key (Seerr's status page answers without one)
    path = "/api/v1/request?take=1" if svc.get("type") == "seerr" else spec.get("status") or spec.get("list", ("/",))[0]
    try:
        services.get_json(svc, path, timeout=20)
        return False, None
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return True, _auth_text(name)
        return False, f"{name} antwortet mit Fehler {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"{name} ist nicht erreichbar ({getattr(e, 'reason', e)})"


def check_all() -> list[dict]:
    targets: list[tuple[str, str, str, Callable[[], tuple[bool, str | None]]]] = []
    if metadata.api_key():
        targets.append(("tmdb", "TMDB", "tmdb", _check_tmdb))
    for svc in services.all_():
        targets.append((f"svc:{svc.get('id')}", svc.get("name") or services.TYPES.get(svc.get("type"), {}).get("label", "Dienst"),
                        svc.get("type") or "", lambda s=svc: _check_service(s)))
    keys = set()
    for key, name, kind, fn in targets:
        keys.add(key)
        try:
            auth, err = fn()
        except Exception as e:  # noqa: BLE001
            auth, err = False, f"{name}: Prüfung fehlgeschlagen ({e})"
        with _lock:
            if not err:
                _misses.pop(key, None)
                if _state.pop(key, None):
                    log.info("%s funktioniert wieder", name)
                    if key == "tmdb":  # titles scanned while it failed get their metadata now
                        metadata.retry_unmatched_async()
                continue
            _misses[key] = _misses.get(key, 0) + 1
            if auth or _misses[key] >= DOWN_AFTER:
                if (_state.get(key) or {}).get("error") != err:
                    log.warning("%s", err)
                    from . import events
                    events.record("service", err[:200])
                _state[key] = {"key": key, "name": name, "kind": kind, "error": err, "auth": auth}
    with _lock:
        for k in [k for k in _state if k not in keys]:  # removed under Dienste meanwhile
            _state.pop(k, None)
    checked.set()
    return problems()


def problems() -> list[dict]:
    with _lock:
        return sorted(_state.values(), key=lambda p: p["name"].lower())


def loop(stop: threading.Event) -> None:
    if stop.wait(3):  # right after the start: an admin opening a page should see the notice at once
        return
    while True:
        try:
            check_all()
        except Exception:  # noqa: BLE001
            log.exception("Dienste-Prüfung")
        if stop.wait(CHECK_EVERY):
            return


def recheck_soon() -> None:
    """After a key was changed: check again right away (in the background)."""
    threading.Thread(target=check_all, daemon=True, name="laterna-health-now").start()

