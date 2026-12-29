"""Finding Sonarr, Radarr & co. in the network (services.discover): the page that answers names the app."""
import asyncio
import http.server
import os
import sys
import tempfile
import threading

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, services, shares  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _server(html: str, status: int = 200):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = html.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_identify_login_page_and_instance_name():
    a = _server("<html><head><title>Login - Radarr</title></head></html>")
    b = _server("<script>window.Sonarr = {urlBase: ''}</script><title>Sonarr 4K</title>")
    c = _server("<title>DiskStation</title>")  # a NAS on port 5000 is not Listenarr
    try:
        f = services._identify(f"http://127.0.0.1:{a.server_port}")
        assert f["type"] == "radarr" and f["title"] == "Radarr", f
        f = services._identify(f"http://127.0.0.1:{b.server_port}")
        assert f["type"] == "sonarr" and f["title"] == "Sonarr 4K", f
        assert services._identify(f"http://127.0.0.1:{c.server_port}") is None
    finally:
        for s in (a, b, c):
            s.shutdown()


def test_identify_seerr_title_with_attributes():
    s = _server('<html><head><meta charSet="utf-8"/><title data-next-head="">Anmelden - Seerr</title></head></html>')
    try:
        f = services._identify(f"http://127.0.0.1:{s.server_port}")
        assert f["type"] == "seerr" and f["title"] == "Seerr", f
    finally:
        s.shutdown()


def test_discover_lists_found_and_marks_known(monkeypatch):
    a = _server("<title>Login - Lidarr</title>")
    b = _server("<title>Login - Radarr</title>")
    port_a, port_b = a.server_port, b.server_port
    monkeypatch.setattr(services, "TYPES", {**services.TYPES, "lidarr": {**services.TYPES["lidarr"], "port": port_a},
                                            "radarr": {**services.TYPES["radarr"], "port": port_b}})
    monkeypatch.setattr(services, "all_", lambda: [{"id": "s1", "type": "radarr", "name": "Mein Radarr", "url": f"http://127.0.0.1:{port_b}/"}])
    monkeypatch.setattr(shares, "known_hosts", lambda: [])
    try:
        found = asyncio.run(services.discover(["127.0.0.1/32"]))
        by = {f["type"]: f for f in found}
        assert set(by) == {"lidarr", "radarr"}, found
        assert not by["lidarr"]["known"] and by["radarr"]["known"] and by["radarr"]["known_name"] == "Mein Radarr"
        assert [f["type"] for f in asyncio.run(services.discover(["127.0.0.1/32"], "lidarr"))] == ["lidarr"]
    finally:
        a.shutdown()
        b.shutdown()
