"""Outgoing webhooks: JSON POST to configured URLs on playback / library events (fire and forget)."""
import json
import logging
import threading
import time

import httpx

from . import __version__, db

log = logging.getLogger("laterna.webhooks")
EVENTS = {
    "media.play": "Wiedergabe gestartet",
    "media.scrobble": "Als gesehen markiert (Ende erreicht)",
    "library.scan": "Mediathek-Scan abgeschlossen",
    "library.new": "Neue Inhalte gefunden",
    "report.new": "Problem gemeldet",
    "test": "Testnachricht",
}


def _send(hook: dict, payload: dict) -> str:
    try:
        r = httpx.post(hook["url"], json=payload, timeout=10, headers={"User-Agent": f"Laterna/{__version__}"})
        status = f"{r.status_code} {time.strftime('%d.%m. %H:%M')}"
    except httpx.HTTPError as e:
        status = f"Fehler: {str(e)[:120]} {time.strftime('%d.%m. %H:%M')}"
    db.ex("UPDATE webhooks SET last_status = ? WHERE id = ?", (status, hook["id"]))
    return status


def dispatch(event: str, data: dict, sync_hook_id: int | None = None) -> str | None:
    """Send event to all enabled hooks that subscribed to it (empty event list = all events)."""
    if not sync_hook_id:
        _log_event(event, data)
        from . import serverconf
        if not serverconf.get("webhooks_enabled"):
            return None
    payload = {"event": event, "time": int(time.time()), "server": db.get_setting("server_name") or "Laterna", **data}
    try:
        hooks = db.q("SELECT * FROM webhooks WHERE enabled = 1" + (" AND id = ?" if sync_hook_id else ""),
                     (sync_hook_id,) if sync_hook_id else ())
    except Exception:  # noqa: BLE001
        return None
    targets = [h for h in hooks if sync_hook_id or not h["events"] or event in json.loads(h["events"] or "[]")]
    if sync_hook_id:
        return _send(targets[0], payload) if targets else None
    for h in targets:
        threading.Thread(target=_send, args=(h, payload), daemon=True, name="laterna-webhook").start()
    return None


def _log_event(event: str, data: dict) -> None:
    from . import events
    title = (data.get("show") or {}).get("title")
    it = data.get("item") or {}
    name = f"{title} – {it.get('title')}" if title else it.get("title")
    lib = (data.get("library") or {}).get("name")
    text = {"media.play": f"{data.get('user')} spielt {name} ({data.get('method')})",
            "media.scrobble": f"{data.get('user')} hat {name} gesehen",
            "library.scan": f"Scan von „{lib}“ abgeschlossen: {data.get('files')} Dateien, {data.get('new')} neu",
            "library.new": None, "report.new": f"Problem gemeldet: {data.get('kind')} bei {name}"}.get(event)
    if text:
        events.record({"media.play": "play", "media.scrobble": "watched", "library.scan": "scan", "report.new": "error"}.get(event, "server"), text)


def item_payload(item_id: int) -> dict:
    it = db.q1("SELECT id, type, title, year, parent_id, season_number, episode_number, library_id FROM items WHERE id = ?", (item_id,))
    if not it:
        return {}
    out = {"item": dict(it)}
    if it["type"] == "episode" and it["parent_id"]:
        season = db.q1("SELECT parent_id FROM items WHERE id = ?", (it["parent_id"],))
        show = db.q1("SELECT id, title FROM items WHERE id = ?", (season["parent_id"],)) if season else None
        if show:
            out["show"] = dict(show)
    return out
