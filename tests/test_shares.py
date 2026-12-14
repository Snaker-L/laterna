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
    monkeypatch.setattr(shares, "smb1_supported", lambda: None)  # not the kernel of the machine running the tests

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
    monkeypatch.setattr(shares, "smb1_supported", lambda: None)

    def run(cmd, timeout=60):
        if "NT1" in cmd:
            return 0, "Disk|Filme|Archiv\nDisk|IPC$|"
        return 1, "protocol negotiation failed: NT_STATUS_CONNECTION_DISCONNECTED"
    monkeypatch.setattr(shares, "_run", run)
    found = shares.list_smb_shares("old-nas")
    assert found == [{"name": "Filme", "comment": "Archiv · nur SMB 1.0", "vers": "1.0"}]


def test_smb1_on_a_host_whose_kernel_cannot(monkeypatch, tmp_path):
    """Docker Desktop/WSL2 and newer kernels are built without SMB 1.0: mount.cifs only says "Invalid argument" -
    the hint must say that it's the host, not suggest SMB 1.0 again."""
    import pytest
    calls = _fake_mount(monkeypatch, tmp_path, lambda v: (32, "mount error(22): Invalid argument"))
    monkeypatch.setattr(shares, "smb1_supported", lambda: False)
    with pytest.raises(RuntimeError) as e:
        shares.mount(_smb("vers=1.0"))
    assert calls == ["vers=1.0"] and "Docker-Host kann kein SMB 1.0" in str(e.value) and "unter „SMB-Version“ wählen" not in str(e.value)
    with pytest.raises(RuntimeError) as e:
        shares.mount(_smb())
    assert "kann das Gerät nur SMB 1.0, geht es hier nicht" in str(e.value)


def test_smb1_support_read_from_the_cifs_driver(monkeypatch, tmp_path):
    files = {}
    real = shares.Path

    class FakePath(type(real())):
        def read_text(self, *a, **k):
            if str(self) in files:
                return files[str(self)]
            raise OSError("fehlt")
    monkeypatch.setattr(shares, "Path", FakePath)
    assert shares.smb1_supported() is None  # driver not loaded
    files["/proc/fs/cifs/DebugData"] = "CIFS Version 2.57\nFeatures: DFS,STATS2,DEBUG,UPCALL(SPNEGO),XATTR,ACL\n"
    assert shares.smb1_supported() is False
    files["/proc/fs/cifs/DebugData"] = "Features: DFS,FSCACHE,ALLOW_INSECURE_LEGACY,XATTR\n"
    assert shares.smb1_supported() is True
    files["/sys/module/cifs/parameters/disable_legacy_dialects"] = "Y\n"
    assert shares.smb1_supported() is False


def test_mount_name_checked(monkeypatch, tmp_path):
    import pytest
    from app import db
    db.init()
    monkeypatch.setattr(shares.config, "MOUNT_ROOT", tmp_path)
    monkeypatch.setattr(shares, "_mounted_paths", lambda: set())
    now = db.now()
    sid = db.ex("INSERT INTO shares(name, slug, type, host, share, read_only, enabled, created_at) VALUES ('A', 'belegt', 'smb', 'h', 's', 1, 1, ?)", (now,))
    assert shares.check_mount_name(" nas-filme ") == "nas-filme"
    assert shares.check_mount_name("belegt", sid) == "belegt"  # its own folder
    (tmp_path / "voll").mkdir()
    (tmp_path / "voll" / "x").write_text("x")
    (tmp_path / "leer").mkdir()
    assert shares.check_mount_name("leer") == "leer"
    for bad in ("", "NAS", "a b", "../x", ".x", "belegt", "voll"):
        with pytest.raises(ValueError):
            shares.check_mount_name(bad)


def test_repath_prefix_moves_libraries_and_titles_only_below_the_old_folder():
    from app import db
    db.init()
    now = db.now()
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES ('Filme R', 'movie', '/mnt/shares/alt_x/Filme', ?)", (now,))
    db.ex("INSERT INTO library_folders (library_id, path) VALUES (?, '/mnt/shares/alt_x/Filme')", (lib,))
    db.ex("INSERT INTO library_folders (library_id, path) VALUES (?, '/mnt/shares/alt_xy/Filme')", (lib,))  # other share, similar name

    def item(**k):
        k = {"library_id": lib, "sort_title": "", "title": "t", "added_at": now, "updated_at": now, "type": "movie", **k}
        return db.ex(f"INSERT INTO items ({','.join(k)}) VALUES ({','.join('?' * len(k))})", tuple(k.values()))
    a = item(path="/mnt/shares/alt_x/Filme/Heat (1995)/Heat (1995).mkv")
    b = item(path="/mnt/shares/alt_xy/Filme/Ran (1985)/Ran (1985).mkv")
    s = item(type="show", folder="/mnt/shares/alt_x/Serien/Bluey")
    assert shares.repath_prefix("/mnt/shares/alt_x", "/mnt/shares/nas") == 1
    assert db.q1("SELECT path FROM items WHERE id = ?", (a,))["path"] == "/mnt/shares/nas/Filme/Heat (1995)/Heat (1995).mkv"
    assert db.q1("SELECT path FROM items WHERE id = ?", (b,))["path"].startswith("/mnt/shares/alt_xy/")  # "_" is no wildcard
    assert db.q1("SELECT folder FROM items WHERE id = ?", (s,))["folder"] == "/mnt/shares/nas/Serien/Bluey"
    assert db.q1("SELECT path FROM libraries WHERE id = ?", (lib,))["path"] == "/mnt/shares/nas/Filme"
    assert sorted(r["path"] for r in db.q("SELECT path FROM library_folders WHERE library_id = ?", (lib,))) == ["/mnt/shares/alt_xy/Filme", "/mnt/shares/nas/Filme"]


def test_only_name_or_read_only_changed_keeps_the_mount():
    s = {"type": "smb", "host": "192.168.1.10", "share": "Media", "username": "u", "password": "pw", "domain": None,
         "options": None, "read_only": 1, "name": "NAS"}
    form = {"type": "smb", "host": "192.168.1.10", "share": "Media", "username": "u", "password": None, "domain": "",
            "options": "", "read_only": False, "name": "NAS neu"}
    assert shares.needs_remount_only(s, form)
    assert not shares.needs_remount_only(s, {**form, "host": "192.168.1.11"})
    assert not shares.needs_remount_only(s, {**form, "password": "anders"})
    assert not shares.needs_remount_only(s, {**form, "options": "vers=2.1"})


def test_read_only_switched_with_remount(monkeypatch, tmp_path):
    import pytest
    calls = []
    monkeypatch.setattr(shares, "mount_point", lambda s: tmp_path / "nas")
    monkeypatch.setattr(shares, "_sudo", lambda: [])
    monkeypatch.setattr(shares, "mounted_read_only", lambda p: calls[-1].endswith(",ro") if calls else None)
    monkeypatch.setattr(shares, "_run", lambda cmd, timeout=60: (calls.append(cmd[2]), (0, ""))[1])
    shares.set_read_only({"name": "NAS", "read_only": 0, "options": None})
    shares.set_read_only({"name": "NAS", "read_only": 1, "options": None})
    shares.set_read_only({"name": "NAS", "read_only": 1, "options": "rw"})
    assert calls == ["remount,rw", "remount,ro", "remount,rw"]
    monkeypatch.setattr(shares, "_run", lambda cmd, timeout=60: (32, "mount: permission denied"))
    with pytest.raises(RuntimeError):
        shares.set_read_only({"name": "NAS", "read_only": 0, "options": None})
