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


# ---------------------------------------------------------------- SMB versions

def _smb(options=None):
    return {"id": 1, "name": "NAS", "slug": "nas", "type": "smb", "host": "nas", "share": "Filme", "username": None, "password": None,
            "domain": None, "options": options, "read_only": 1}


def test_smb_version_from_options():
    assert shares.smb_version(_smb()) is None
    assert shares.smb_version(_smb("vers=2.1,uid=0")) == "2.1"
    assert shares.smb_version(_smb("uid=0, vers=1.0")) == "1.0"


def test_options_vers_override():
    o = shares._options(_smb(), "3.1.1")
    assert "vers=3.1.1" in o and o.count("vers=") == 1
    assert shares._options(_smb("vers=2.0")).count("vers=") == 1 and "vers=2.0" in shares._options(_smb("vers=2.0"))


def _fake_mount(monkeypatch, tmp_path, answers):
    calls = []
    monkeypatch.setattr(shares, "mount_point", lambda s: tmp_path / s["slug"])
    monkeypatch.setattr(shares, "is_mounted", lambda p: False)
    monkeypatch.setattr(shares, "_sudo", lambda: [])
    monkeypatch.setattr(shares, "_cred_file", lambda s: tmp_path / "cred")

    def run(cmd, timeout=60):
        opts = cmd[cmd.index("-o") + 1]
        calls.append(next(o for o in opts.split(",") if o.startswith("vers=")))
        return answers(calls[-1])
    monkeypatch.setattr(shares, "_run", run)
    return calls


def test_mount_auto_steps_down_to_what_the_nas_speaks(monkeypatch, tmp_path):
    calls = _fake_mount(monkeypatch, tmp_path, lambda v: (0, "") if v == "vers=2.1" else (32, "mount error(95): Operation not supported"))
    shares.mount(_smb())
    assert calls == ["vers=3.1.1", "vers=3.0", "vers=2.1"]


def test_mount_auto_never_falls_back_to_smb1(monkeypatch, tmp_path):
    import pytest
    calls = _fake_mount(monkeypatch, tmp_path, lambda v: (32, "mount error(112): Host is down"))
    with pytest.raises(RuntimeError) as e:
        shares.mount(_smb())
    assert calls == ["vers=3.1.1", "vers=3.0", "vers=2.1", "vers=2.0"] and "SMB 1.0" in str(e.value)


def test_mount_wrong_password_no_step_down(monkeypatch, tmp_path):
    import pytest
    calls = _fake_mount(monkeypatch, tmp_path, lambda v: (32, "mount error(13): Permission denied"))
    with pytest.raises(RuntimeError):
        shares.mount(_smb())
    assert calls == ["vers=3.1.1"]


def test_mount_chosen_version_only(monkeypatch, tmp_path):
    calls = _fake_mount(monkeypatch, tmp_path, lambda v: (0, ""))
    shares.mount(_smb("vers=1.0"))
    assert calls == ["vers=1.0"]


def test_list_smb1_only_device(monkeypatch):
    monkeypatch.setattr(shares.shutil, "which", lambda x: "/usr/bin/smbclient")

    def run(cmd, timeout=60):
        if "NT1" in cmd:
            return 0, "Disk|Filme|Archiv\nDisk|IPC$|"
        return 1, "protocol negotiation failed: NT_STATUS_CONNECTION_DISCONNECTED"
    monkeypatch.setattr(shares, "_run", run)
    found = shares.list_smb_shares("old-nas")
    assert found == [{"name": "Filme", "comment": "Archiv · nur SMB 1.0", "vers": "1.0"}]
