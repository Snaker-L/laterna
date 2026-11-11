"""Age ratings: content_rating text (FSK, FSK-AT, US MPAA/TV) -> minimum age, inherited by seasons and episodes."""
import re
import sqlite3

US = {"G": 0, "TV-Y": 0, "TV-G": 0, "TV-Y7": 6, "TV-Y7-FV": 6, "PG": 6, "TV-PG": 6, "PG-13": 12, "TV-14": 14,
      "R": 16, "TV-MA": 18, "NC-17": 18, "NR": None, "UNRATED": None}
UK = {"U": 0, "PG": 6, "12": 12, "12A": 12, "15": 15, "18": 18, "R18": 18}


def age_of(rating: str | None) -> int | None:
    """'12', 'FSK 16', '16 (DE)', 'PG-13 (US)', 'TV-MA' -> 12, 16, 16, 12, 18. Unknown -> None."""
    if not rating:
        return None
    r = rating.strip().upper()
    r = re.sub(r"\s*\([A-Z]{2}\)$", "", r)          # "16 (DE)"
    r = re.sub(r"^(FSK|FSF|JMK|AB|AGE)\s*[-:]?\s*", "", r)
    if r in US:
        return US[r]
    if r in UK:
        return UK[r]
    m = re.match(r"^(\d{1,2})\+?$", r)
    return int(m.group(1)) if m else None


def refresh_all(conn: sqlite3.Connection) -> None:
    """Recompute age_rating for all movies/shows; seasons take the show's rating unless they have one of their own
    (set by hand, e.g. the FSK of that season's release); episodes always follow their season."""
    for row in conn.execute("SELECT id, content_rating FROM items WHERE type IN ('movie','show','video') AND content_rating IS NOT NULL").fetchall():
        conn.execute("UPDATE items SET age_rating = ? WHERE id = ?", (age_of(row[1]), row[0]))
    conn.execute("""UPDATE items SET age_rating = (SELECT s.age_rating FROM items s WHERE s.id = items.parent_id)
                    WHERE type = 'season' AND (content_rating IS NULL OR content_rating = '')""")
    for row in conn.execute("SELECT id, content_rating FROM items WHERE type = 'season' AND content_rating IS NOT NULL AND content_rating != ''").fetchall():
        conn.execute("UPDATE items SET age_rating = ? WHERE id = ?", (age_of(row[1]), row[0]))
    conn.execute("""UPDATE items SET age_rating = (SELECT s.age_rating FROM items s WHERE s.id = items.parent_id)
                    WHERE type = 'episode' AND parent_id IS NOT NULL""")


def refresh_item(item_id: int) -> None:
    from . import db
    it = db.q1("SELECT id, type, content_rating FROM items WHERE id = ?", (item_id,))
    if not it:
        return
    age = age_of(it["content_rating"])
    if it["type"] == "season" and not it["content_rating"]:  # cleared by hand: back to the show's rating
        parent = db.q1("SELECT s.age_rating FROM items i JOIN items s ON s.id = i.parent_id WHERE i.id = ?", (item_id,))
        age = parent["age_rating"] if parent else None
    db.ex("UPDATE items SET age_rating = ? WHERE id = ?", (age, item_id))
    if it["type"] == "show":
        db.ex("UPDATE items SET age_rating = ? WHERE parent_id = ? AND type = 'season' AND (content_rating IS NULL OR content_rating = '')", (age, item_id))
        for s in db.q("SELECT id, content_rating FROM items WHERE parent_id = ? AND type = 'season' AND content_rating IS NOT NULL AND content_rating != ''", (item_id,)):
            db.ex("UPDATE items SET age_rating = ? WHERE id = ?", (age_of(s["content_rating"]), s["id"]))
        db.ex("""UPDATE items SET age_rating = (SELECT s.age_rating FROM items s WHERE s.id = items.parent_id)
                 WHERE type = 'episode' AND parent_id IN (SELECT id FROM items WHERE parent_id = ? AND type = 'season')""", (item_id,))
    elif it["type"] == "season":
        db.ex("UPDATE items SET age_rating = ? WHERE parent_id = ? AND type = 'episode'", (age, item_id))
