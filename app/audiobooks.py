"""Hörbücher: Cover und Beschreibung aus Listenarr (Dienste-Liste, Typ "listenarr").

Hörbuch-Mediatheken sind Musik-Mediatheken mit dem Symbol "book": Autor = Künstler, Hörbuch = Album. Ein Album ohne
eigenes Cover (cover.jpg/folder.jpg im Ordner, Cover in den Tags) bekommt das Cover aus Listenarr, eines ohne
Beschreibung deren Text. Zuordnung: Ordnername des Hörbuchs = Ordnername in Listenarr (basePath/filePath), sonst
Titel und Autor."""
import logging
import os

from . import db, services
from .completeness import _norm

log = logging.getLogger("laterna.audiobooks")


def _books() -> list[dict]:
    out = []
    for svc in services.of_type("listenarr"):
        try:
            data = services.get_json(svc, "/api/v1/library", timeout=60)
        except Exception as e:  # noqa: BLE001
            log.warning("%s nicht erreichbar: %s", svc.get("name"), e)
            continue
        out.extend(data if isinstance(data, list) else (data or {}).get("items") or [])
    return out


def _folder_keys(b: dict) -> set[str]:
    keys = set()
    for p in (b.get("basePath"), b.get("filePath")):
        if p:
            p = p.rstrip("/\\").replace("\\", "/")
            if os.path.splitext(p)[1]:  # a file: its folder
                p = os.path.dirname(p)
            if k := _norm(os.path.basename(p)):
                keys.add(k)
    return keys


def _authors(b: dict) -> set[str]:
    a = b.get("authors") or ([b["author"]] if b.get("author") else [])
    return {_norm(x if isinstance(x, str) else (x or {}).get("name", "")) for x in a} - {""}


def backfill() -> int:
    if not services.of_type("listenarr"):
        return 0
    albums = db.q("""SELECT a.*, ar.title artist FROM items a JOIN libraries l ON l.id = a.library_id
                     LEFT JOIN items ar ON ar.id = a.parent_id
                     WHERE a.type = 'album' AND a.missing = 0 AND l.type = 'music' AND l.icon = 'book'
                       AND (a.has_poster = 0 OR a.overview IS NULL)""")
    if not albums:
        return 0
    books = _books()
    if not books:
        return 0
    by_folder = {k: b for b in books for k in _folder_keys(b)}
    done = 0
    for al in albums:
        tr = db.q1("SELECT path FROM items WHERE parent_id = ? AND type = 'track' AND path IS NOT NULL LIMIT 1", (al["id"],))
        b = by_folder.get(_norm(os.path.basename(os.path.dirname(tr["path"])))) if tr else None
        if not b:
            t, a = _norm(al["title"]), _norm(al.get("artist") or "")
            b = next((x for x in books if _norm(x.get("title", "")) == t and (not a or not _authors(x) or a in _authors(x))), None)
        if not b:
            continue
        changed = False
        if not al["has_poster"] and (b.get("imageUrl") or "").startswith("http"):
            from .metadata import _download_url  # noqa: PLC0415
            _download_url(None, al["id"], "poster", b["imageUrl"])
            changed = True
        if al["overview"] is None and b.get("description"):
            db.ex("UPDATE items SET overview = ? WHERE id = ?", (b["description"], al["id"]))
            changed = True
        done += changed
    if done:
        log.info("Listenarr: %d Hörbücher mit Cover/Beschreibung ergänzt", done)
    return done
