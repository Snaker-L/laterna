"""Server event log for "Benachrichtigungen" (in memory, newest first in the API)."""
import collections
import time

EVENTS: collections.deque = collections.deque(maxlen=500)
ICONS = {"server": "📣", "scan": "🔍", "play": "▶", "watched": "✓", "share": "🗄", "error": "⚠", "user": "👤", "convert": "⚙"}


def record(kind: str, text: str) -> None:
    EVENTS.append({"t": time.time(), "kind": kind, "icon": ICONS.get(kind, "•"), "text": text})


def page(n: int = 1, per: int = 50) -> dict:
    items = list(reversed(EVENTS))
    pages = max(1, (len(items) + per - 1) // per)
    n = max(1, min(n, pages))
    return {"page": n, "pages": pages, "events": items[(n - 1) * per:n * per]}
