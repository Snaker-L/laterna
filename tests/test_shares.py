"""NFS exports with spaces in the path and the hint when an NFS server answers "access denied"."""
import os
import sys
import tempfile

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import shares  # noqa: E402

SHOWMOUNT = "/mnt/pool/vol1/Media - Archiv 192.168.1.50\n/srv/media   *\n/export/a (everyone)\n"


def test_export_path_with_spaces():
    ex = shares._parse_exports(SHOWMOUNT)
    assert [x["name"] for x in ex] == ["/mnt/pool/vol1/Media - Archiv", "/srv/media", "/export/a"]
    assert [x["clients"] for x in ex] == ["192.168.1.50", "*", "(everyone)"]


def test_source_keeps_spaces():
    assert shares.source({"type": "nfs", "host": "192.168.1.20", "share": "/mnt/pool/vol1/Media - Archiv"}) == \
        "192.168.1.20:/mnt/pool/vol1/Media - Archiv"


def test_denied_hint_truncated_path(monkeypatch):
    monkeypatch.setattr(shares, "list_nfs_exports", lambda host: shares._parse_exports(SHOWMOUNT))
    h = shares._nfs_denied_hint({"type": "nfs", "host": "192.168.1.20", "share": "/mnt/pool/vol1/Media"})
    assert "gibt es nicht" in h and "Media - Archiv" in h


def test_denied_hint_client_not_allowed(monkeypatch):
    monkeypatch.setattr(shares, "list_nfs_exports", lambda host: shares._parse_exports(SHOWMOUNT))
    h = shares._nfs_denied_hint({"type": "nfs", "host": "192.168.1.20", "share": "/mnt/pool/vol1/Media - Archiv"})
    assert "192.168.1.50" in h and "Docker-Host" in h


def test_denied_hint_nas_alias_path(monkeypatch):
    # the NAS web UI shows "/nfs/Media - Archiv" for the export showmount lists as "/mnt/pool/vol1/Media - Archiv"
    monkeypatch.setattr(shares, "list_nfs_exports", lambda host: shares._parse_exports(SHOWMOUNT))
    h = shares._nfs_denied_hint({"type": "nfs", "host": "192.168.1.20", "share": "/nfs/Media - Archiv"})
    assert "192.168.1.50" in h and "gibt es nicht" not in h
