"""In-memory ring buffer of recent log lines for the console in the settings."""
import collections
import logging

LINES: collections.deque = collections.deque(maxlen=2000)


class BufferHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            LINES.append({"t": record.created, "level": record.levelname, "name": record.name, "msg": self.format(record)})
        except Exception:  # noqa: BLE001
            pass


def install() -> None:
    h = BufferHandler(logging.INFO)
    h.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger().addHandler(h)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).addHandler(h)
