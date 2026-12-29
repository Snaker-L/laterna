"""Changing pictures (like the big streaming services): every few days each title shows another poster/background
from a small set - the ones the admin ticked for it, or (setting) the first ones TMDB has. Own pictures set by hand
stay put. The choice per title lives in items.extra (art_pool, art_rot: which one is shown now), the settings in
serverconf (art_rotate*), so both survive updates and are part of the backup."""
import logging
import random
import threading
import time

from . import db, events, metadata, serverconf

log = logging.getLogger("laterna.artrotate")

LAST_KEY = "art_rotate_last"
KINDS = ("poster", "backdrop")
state = {"running": False, "done": 0, "total": 0, "changed": 0, "current": "", "finished_at": 0, "mode": ""}
_lock = threading.Lock()


def libs() -> list[int]:
    return [int(x) for x in (serverconf.get("art_rotate_libs") or "").split(",") if x.strip().isdigit()]


def kinds() -> list[str]:
    return [k for k in (serverconf.get("art_rotate_kinds") or "").split(",") if k in KINDS]


def count() -> int:
    return serverconf.get("art_rotate_count")


def pools(item_id: int) -> dict:
    _, ex = metadata._extra_of(item_id)
    return {k: list(v) for k, v in (ex.get("art_pool") or {}).items() if k in KINDS and v}


def set_pool(item_id: int, kind: str, paths: list[str]) -> list[str]:
    """The pictures ticked for a title (at most the set number). Each must be one Laterna offered for it."""
    if kind not in KINDS:
        raise ValueError("Ungültige Auswahl")
    paths = list(dict.fromkeys(p for p in paths if p))
    if len(paths) > count():
        raise ValueError(f"Höchstens {count()} Bilder je Titel – die Anzahl lässt sich oben ändern")
    for p in paths:
        metadata._check_art(item_id, kind, p)
    cur = pools(item_id)
    if paths:
        cur[kind] = paths
    else:
        cur.pop(kind, None)
    metadata._set_extra(item_id, "art_pool", cur)
    return paths


def _pool_for(item: dict, kind: str) -> list[str]:
    own = pools(item["id"]).get(kind)
    if own:
        return own
    if not serverconf.get("art_rotate_auto"):
        return []
    std = metadata.art_defaults(item["id"]).get(kind)
    return list(dict.fromkeys(([std] if std else []) + metadata.tmdb_art_paths(item, kind, count())))[:count()]


def status() -> dict:
    last = int(db.get_setting(LAST_KEY) or 0)
    days = serverconf.get("art_rotate_days")
    return {**state, "last": last, "next": (last + days * 86400) if serverconf.get("art_rotate") and last else 0}


def tick() -> None:
    """From the scheduler (every minute): change the pictures when it is time."""
    if not serverconf.get("art_rotate") or not libs() or not kinds() or state["running"]:
        return
    last = int(db.get_setting(LAST_KEY) or 0)
    if time.time() - last >= serverconf.get("art_rotate_days") * 86400:
        start()


def start(mode: str = "rotate") -> dict:
    with _lock:
        if state["running"]:
            raise ValueError("Die Bilder werden gerade gewechselt – bitte warten")
        state.update(running=True, done=0, total=0, changed=0, current="", mode=mode)
    if mode == "rotate":
        db.set_setting(LAST_KEY, str(int(time.time())))
    threading.Thread(target=_run if mode == "rotate" else _restore, daemon=True, name="laterna-artrotate").start()
    return status()


def _titles() -> list[dict]:
    ids = libs()
    if not ids:
        return []
    return db.q(f"SELECT * FROM items WHERE library_id IN ({','.join('?' * len(ids))}) AND type IN ('movie','show') AND missing = 0",
                tuple(ids))


def _run() -> None:
    try:
        rows = _titles()
        state["total"] = len(rows)
        for item in rows:
            state["current"] = item["title"]
            manual = metadata.manual_art(item["id"])
            for kind in kinds():
                if kind in manual:  # set by hand: stays
                    continue
                try:
                    pool = _pool_for(item, kind)
                    _, ex = metadata._extra_of(item["id"])
                    rot = dict(ex.get("art_rot") or {})
                    choices = [p for p in pool if p != rot.get(kind)]
                    if not choices:
                        continue
                    pick = random.choice(choices)
                    if metadata._apply_art(item["id"], kind, pick):
                        rot[kind] = pick
                        metadata._set_extra(item["id"], "art_rot", rot)
                        state["changed"] += 1
                except Exception as e:  # noqa: BLE001 - one title must not stop the others
                    log.warning("Bild für %s nicht gewechselt: %s", item["title"], e)
            state["done"] += 1
        msg = f"Wechselnde Bilder: {state['changed']} neue Bilder bei {state['total']} Titeln"
        log.info(msg)
        events.record("server", msg)
    finally:
        state.update(running=False, current="", finished_at=int(time.time()))


def _restore() -> None:
    """Every title that shows a changing picture gets its standard picture back (when switching the feature off)."""
    try:
        rows = [r for r in db.q("SELECT id, title, extra FROM items WHERE extra LIKE '%art_rot%'")]
        state["total"] = len(rows)
        for item in rows:
            state["current"] = item["title"]
            _, ex = metadata._extra_of(item["id"])
            for kind in list((ex.get("art_rot") or {}).keys()):
                try:
                    metadata.reset_artwork(item["id"], kind)
                    state["changed"] += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("Standardbild für %s nicht wiederhergestellt: %s", item["title"], e)
            state["done"] += 1
        events.record("server", f"Wechselnde Bilder: {state['changed']} Standardbilder wiederhergestellt")
    finally:
        state.update(running=False, current="", finished_at=int(time.time()))
