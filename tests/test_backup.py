"""Sicherung und Wiederherstellung: Verschlüsselung (falsches Passwort, abgeschnitten), Teile (ohne Mediathek werden
die Inhalte geleert), Ziel Ordner mit Aufbewahrung, Wiederherstellen inkl. Dateien; dazu der Abspiel-Check."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import zipfile
from pathlib import Path

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import backup, config, db, playcheck  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _lib_item(title="Beispielfilm", path="/m/beispiel.mkv", media=None, size=5 * 1024 * 1024, duration=5400.0):
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"Lib {time.time_ns()}", f"/x/{time.time_ns()}", db.now()))
    return db.ex("""INSERT INTO items(library_id, type, title, sort_title, path, size, duration, media_info, added_at, updated_at)
                    VALUES(?, 'movie', ?, ?, ?, ?, ?, ?, ?, ?)""",
                 (lib, title, title, path, size, duration, json.dumps(media if media is not None else
                  {"streams": [{"type": "video", "codec": "h264"}, {"type": "audio", "codec": "aac"}]}), db.now(), db.now()))


def test_encryption_roundtrip_wrong_password_and_truncation(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(os.urandom(backup.CHUNK * 2 + 123))
    enc, out = tmp_path / "a.enc", tmp_path / "a.out"
    backup.encrypt_file(src, enc, "geheim1234")
    assert backup.is_encrypted(enc) and src.read_bytes()[:64] not in enc.read_bytes()
    backup.decrypt_file(enc, out, "geheim1234")
    assert out.read_bytes() == src.read_bytes()
    with pytest.raises(ValueError, match="Passwort"):
        backup.decrypt_file(enc, out, "falsch12345")
    cut = tmp_path / "cut.enc"
    data = enc.read_bytes()
    cut.write_bytes(data[:len(backup.MAGIC) + 16 + 4 + 12 + backup.CHUNK + 16])  # nur der erste Block
    with pytest.raises(ValueError, match="unvollständig|Passwort"):
        backup.decrypt_file(cut, out, "geheim1234")


def test_settings_only_backup_empties_the_library(tmp_path):
    _lib_item()
    db.set_setting("server_name", "Testserver")
    arc = backup.create_archive(["settings"])
    try:
        with zipfile.ZipFile(arc) as z:
            man = json.loads(z.read("manifest.json"))
            assert man["parts"] == ["settings"] and not man["encrypted"]
            (tmp_path / "x.db").write_bytes(z.read("laterna.db"))
        c = sqlite3.connect(str(tmp_path / "x.db"))
        assert c.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM libraries").fetchone()[0] > 0
        assert c.execute("SELECT value FROM settings WHERE key = 'server_name'").fetchone()[0] == "Testserver"
        c.close()
    finally:
        arc.unlink(missing_ok=True)
    # Mediathek gewählt -> Einstellungen sind immer dabei
    arc = backup.create_archive(["library"])
    try:
        with zipfile.ZipFile(arc) as z:
            assert json.loads(z.read("manifest.json"))["parts"] == ["settings", "library"]
    finally:
        arc.unlink(missing_ok=True)


def test_folder_target_keeps_only_the_newest(tmp_path):
    db.set_setting("backup", json.dumps({"parts": ["settings"], "keep": 2, "auto": True, "every_days": 3,
                                         "target": {"type": "folder", "path": str(tmp_path / "ziel")}}))
    names = []
    for _ in range(3):
        names.append(backup.run_backup()["name"])
        time.sleep(1.1)  # Name enthält die Sekunde
    left = sorted(x["name"] for x in backup.target().list())
    assert left == sorted(names[-2:])
    assert json.loads(db.get_setting("backup_last"))["ok"] is True
    assert not backup.due()


def test_encrypted_backup_restores_database_and_files(tmp_path):
    (config.CONFIG_DIR / "avatars").mkdir(parents=True, exist_ok=True)
    (config.CONFIG_DIR / "avatars" / "7.jpg").write_bytes(b"bild")
    db.set_setting("server_name", "Vorher")
    arc = backup.create_archive(["settings", "library", "avatars"], "geheim1234")
    keep = tmp_path / arc.name
    arc.replace(keep)
    with pytest.raises(ValueError, match="Passwort"):
        backup.inspect(keep)
    assert backup.inspect(keep, "geheim1234")["parts"] == ["settings", "library", "avatars"]
    # danach geändert: das Wiederherstellen bringt den Stand der Sicherung zurück
    db.set_setting("server_name", "Nachher")
    (config.CONFIG_DIR / "avatars" / "7.jpg").unlink()
    r = backup.restore(keep, "geheim1234")
    assert r["restart"] and db.get_setting("server_name") == "Vorher"
    assert (config.CONFIG_DIR / "avatars" / "7.jpg").read_bytes() == b"bild"


def test_archive_paths_outside_the_config_are_never_written(tmp_path):
    bad = tmp_path / "boese.laterna"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "laterna", "parts": ["avatars"], "created": 0, "version": "x"}))
        z.writestr("files/avatars/../../ausbruch.txt", "x")
        z.writestr("files/andere/datei.txt", "x")
    backup.restore(bad, "", ["avatars"])
    assert not (config.CONFIG_DIR.parent / "ausbruch.txt").exists() and not (config.CONFIG_DIR / "andere").exists()


def test_password_rules(tmp_path):
    with pytest.raises(ValueError):
        backup.set_password("kurz")
    backup.set_password("langesPasswort")
    assert backup.password() == "langesPasswort" and backup.public_settings()["password_set"]
    backup.set_password("")
    assert backup.password() == ""


# ---------------------------------------------------------------- Abspiel-Check

def test_playcheck_finds_disc_images_broken_and_empty_files():
    iso = _lib_item("Disc", "/m/disc.iso")
    broken = _lib_item("Kaputt", "/m/kaputt.mkv", media={})
    empty = _lib_item("Leer", "/m/leer.mkv", size=10)
    silent = _lib_item("Stumm", "/m/stumm.mkv", media={"streams": [{"type": "video", "codec": "h264"}]})
    ok = _lib_item("Gut", "/m/gut.mkv")
    found = {r["id"]: [p["kind"] for p in r["problems"]] for r in playcheck.report()["items"]}
    assert found[iso] == ["disc"] and found[broken] == ["unreadable"] and found[empty] == ["empty"] and found[silent] == ["noaudio"]
    assert ok not in found


def test_playcheck_deep_result_counts_only_while_the_file_is_unchanged():
    it = _lib_item("Abgebrochen", "/m/abgebrochen.mkv")
    row = db.q1("SELECT size, mtime FROM items WHERE id = ?", (it,))
    db.ex("INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?, 'Invalid data found', ?, ?, ?)", (it, row["size"], row["mtime"], db.now()))
    assert [p["kind"] for r in playcheck.report()["items"] if r["id"] == it for p in r["problems"]] == ["damaged"]
    db.ex("UPDATE items SET size = size + 1 WHERE id = ?", (it,))  # Datei ersetzt: alte Prüfung gilt nicht mehr
    assert not [r for r in playcheck.report()["items"] if r["id"] == it]


def test_timestamp_complaints_of_the_check_are_no_damage_and_false_alarms_can_be_hidden():
    it = _lib_item("Zeitstempel", "/m/zeitstempel.mkv")
    row = db.q1("SELECT size, mtime FROM items WHERE id = ?", (it,))
    msg = "[null @ 0x1] Application provided invalid, non monotonically increasing dts to muxer in stream 0: 2 >= 2"
    db.ex("INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?, ?, ?, ?, ?)", (it, msg, row["size"], row["mtime"], db.now()))
    assert not [r for r in playcheck.report()["items"] if r["id"] == it]
    assert it in playcheck._stale_harmless()  # wird bei der nächsten Prüfung mit dem neuen Filter noch einmal angesehen
    bad = _lib_item("Stumm2", "/m/stumm2.mkv", media={"streams": [{"type": "video", "codec": "h264"}]})
    entry = next(r for r in playcheck.report()["items"] if r["id"] == bad)
    assert not entry["ignored"] and entry["problems"][0]["todo"]
    playcheck.set_ignored(bad, True)
    assert next(r for r in playcheck.report()["items"] if r["id"] == bad)["ignored"]
    db.ex("UPDATE items SET size = size + 1 WHERE id = ?", (bad,))  # Datei geändert: wieder sichtbar
    assert not next(r for r in playcheck.report()["items"] if r["id"] == bad)["ignored"]


def test_redownload_deletes_only_the_file_radarr_really_has(monkeypatch):
    from app import arr, services
    it = _lib_item("Ersatz", "/m/Ersatz (2001)/Ersatz (2001).mkv")
    svc = {"name": "Radarr", "url": "http://radarr.invalid", "api_key": "k"}
    rec = {"id": 7, "_svc": svc, "movieFile": {"id": 70, "relativePath": "Ersatz (2001) andere.mkv"}}
    monkeypatch.setattr(arr, "_maps", lambda: {"movies": {arr._norm("Ersatz (2001)"): rec}})
    calls = []
    monkeypatch.setattr(services, "send_json", lambda s, m, p, b=None, timeout=60: calls.append((m, p, b)))
    with pytest.raises(LookupError):
        playcheck.redownload(it)
    assert calls == []
    rec["movieFile"]["relativePath"] = "Ersatz (2001).mkv"
    assert "sucht" in playcheck.redownload(it)
    assert calls == [("DELETE", "/api/v3/moviefile/70", None), ("POST", "/api/v3/command", {"name": "MoviesSearch", "movieIds": [7]})]


def test_deep_check_reports_a_missing_file(monkeypatch):
    monkeypatch.setattr(playcheck, "RETRY_MISSING", ())
    assert playcheck.deep_check(str(Path(tempfile.gettempdir()) / "gibt-es-nicht.mkv"), 100) == "[skip] Datei nicht gefunden"


def test_failed_checks_are_not_damage_and_damage_knows_where():
    assert playcheck.classify("[skip] Zeitüberschreitung beim Lesen")[0] == "unchecked"
    assert playcheck.classify("Zeitüberschreitung beim Lesen (Datei/NAS zu langsam oder hängt)")[0] == "unchecked"  # alte Einträge
    assert playcheck.classify("ffmpeg rc=-9")[0] == "unchecked"
    assert playcheck.classify("[hevc @ 0x1] RPU validation failed: 0 <= el_bit_depth_minus8 = 32 <= 8")[0] is None
    assert playcheck.classify("[at=6720] [h264 @ 0x1] Invalid NAL unit size") == ("damaged", 6720, "[h264 @ 0x1] Invalid NAL unit size")
    it = _lib_item("Langsam", "/m/langsam.mkv")
    row = db.q1("SELECT size, mtime FROM items WHERE id = ?", (it,))
    db.ex("INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?, '[skip] Zeitüberschreitung', ?, ?, ?)", (it, row["size"], row["mtime"], db.now()))
    assert [p["kind"] for r in playcheck.report()["items"] if r["id"] == it for p in r["problems"]] == ["unchecked"]
    assert it in playcheck._stale_harmless()  # die nächste Prüfung versucht es wieder
    assert "Bild" in playcheck.explain("damaged", "[h264 @ 0x1] gray chroma")
    assert "Ton" in playcheck.explain("damaged", "[eac3 @ 0x1] error decoding the audio block")
    assert "unvollständig" in playcheck.explain("damaged", "[matroska @ 0x1] Truncating packet")
    assert "Arbeitsspeicher" in playcheck.explain("unchecked", "Prüfung abgebrochen (Signal 9)")
    # alte, zusammengefasste Meldungen sind kein Befund mehr und werden neu geprüft
    assert playcheck.classify("[at=5943] Last message repeated 52 times")[0] is None


# ---------------------------------------------------------------- Zeitplan und Cloud-Speicher

def test_fixed_time_waits_for_the_hour_and_the_maintenance_skips_it(monkeypatch):
    db.set_setting("backup", json.dumps({**backup.DEFAULTS, "auto": True, "every_days": 1, "at": "03:30"}))
    slot = 1_000_000_000.0
    monkeypatch.setattr(backup, "_slot_today", lambda at: slot)
    db.set_setting("backup_last", json.dumps({"at": int(slot - 86400)}))
    monkeypatch.setattr(backup.time, "time", lambda: slot - 60)   # 03:29: noch nicht
    started = []
    monkeypatch.setattr(backup.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: started.append(kw)})())
    backup.tick()
    assert not started
    monkeypatch.setattr(backup.time, "time", lambda: slot + 60)   # 03:31: jetzt
    backup.tick()
    assert started and started[0]["kwargs"] == {"maintenance": False}
    assert backup.run_scheduled(maintenance=True) is None          # nächtliche Wartung lässt die feste Uhrzeit in Ruhe
    db.set_setting("backup_last", json.dumps({"at": int(slot + 30)}))
    assert not backup.due()                                        # heute schon gesichert
    with pytest.raises(ValueError):
        backup.save_settings({"at": "25:00"})
    db.set_setting("backup", "{}")


def test_cloud_login_is_swapped_for_its_token_and_secrets_stay_per_provider(monkeypatch):
    from app import cloud
    tok = {"access_token": "a", "refresh_token": "r", "expires": time.time() + 3600}
    monkeypatch.setitem(cloud._flows, "f1", {"provider": "dropbox", "state": "done", "token": tok, "account": "konto@example.org", "expires": time.time() + 600})
    t = backup.complete_target({"type": "cloud", "provider": "dropbox", "login": "f1"}, {})
    assert t["token"] == tok and t["account"] == "konto@example.org" and "login" not in t
    with pytest.raises(ValueError):
        backup.complete_target({"type": "cloud", "provider": "onedrive", "login": "f1"}, {})
    cur = {"type": "cloud", "provider": "dropbox", "token": tok, "account": "konto@example.org"}
    assert backup.complete_target({"type": "cloud", "provider": "dropbox"}, cur)["token"] == tok
    assert "token" not in backup.complete_target({"type": "cloud", "provider": "gdrive"}, cur)
    pub = dict(cur)
    monkeypatch.setattr(backup, "settings", lambda: {**backup.DEFAULTS, "target": pub})
    assert backup.public_settings()["target"]["token"] == "" and backup.public_settings()["target"]["token_set"]


class _Resp:
    def __init__(self, data=None, status=200, headers=None):
        self.status_code, self._d, self.headers, self.text = status, data or {}, headers or {}, json.dumps(data or {})

    def json(self):
        return self._d


class _FakeHttp:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, content=None, json=None, data=None, headers=None, params=None):
        self.calls.append(("POST", url, content, json, headers or {}))
        if url.endswith("/upload_session/start"):
            return _Resp({"session_id": "S"})
        if url.endswith("createUploadSession"):
            return _Resp({"uploadUrl": "https://upload.example/u"})
        return _Resp({})

    def put(self, url, content=None, headers=None):
        self.calls.append(("PUT", url, content, None, headers or {}))
        return _Resp({})


@pytest.mark.parametrize("size", [3, 10])
def test_dropbox_uploads_in_sessions_with_the_right_offsets(monkeypatch, tmp_path, size):
    from app import cloud
    calls = []
    monkeypatch.setattr(cloud, "CHUNK", 4)
    monkeypatch.setattr(cloud, "_http", lambda: _FakeHttp(calls))
    f = tmp_path / "x"
    f.write_bytes(bytes(range(size)))
    t = cloud.CloudTarget({"type": "cloud", "provider": "dropbox", "token": {"access_token": "a", "refresh_token": "r", "expires": time.time() + 3600}})
    t.put(f, "laterna-backup-x.laterna")
    steps = [(c[1].rsplit("/", 1)[-1], c[2], json.loads(c[4]["Dropbox-API-Arg"]).get("cursor", {}).get("offset")) for c in calls]
    got = b"".join(c[1] for c in steps)
    assert got == f.read_bytes() and steps[0][0] == "start" and steps[-1][0] == "finish"
    pos = len(steps[0][1])
    for name, body, off in steps[1:]:   # jede Fortsetzung beginnt genau dort, wo die vorige aufgehört hat
        assert off == pos
        pos += len(body)
    assert json.loads(calls[-1][4]["Dropbox-API-Arg"])["commit"]["path"] == "/laterna-backup-x.laterna"


def test_onedrive_upload_sends_byte_ranges_without_the_login(monkeypatch, tmp_path):
    from app import cloud
    calls = []
    monkeypatch.setattr(cloud, "CHUNK", 4)
    monkeypatch.setattr(cloud, "_http", lambda: _FakeHttp(calls))
    f = tmp_path / "x"
    f.write_bytes(b"0123456789")
    cloud.CloudTarget({"type": "cloud", "provider": "onedrive", "token": {"access_token": "a", "expires": time.time() + 3600}}).put(f, "n")
    puts = [c for c in calls if c[0] == "PUT"]
    assert [p[4]["Content-Range"] for p in puts] == ["bytes 0-3/10", "bytes 4-7/10", "bytes 8-9/10"]
    assert all("Authorization" not in p[4] for p in puts)


def test_expired_access_is_renewed_and_saved(monkeypatch):
    from app import cloud
    old = {"access_token": "alt", "refresh_token": "r1", "expires": 0}
    monkeypatch.setattr(cloud, "refresh", lambda p, tok, t=None: {**tok, "access_token": "neu", "refresh_token": "r2", "expires": time.time() + 3600})
    db.set_setting("backup", json.dumps({"target": {"type": "cloud", "provider": "onedrive", "token": old}}))
    tg = backup.target({"type": "cloud", "provider": "onedrive", "token": dict(old)})
    assert tg._access() == "neu"
    assert json.loads(db.get_setting("backup"))["target"]["token"]["refresh_token"] == "r2"
    db.set_setting("backup", "{}")


def test_onedrive_new_logins_use_only_the_app_folder(monkeypatch, tmp_path):
    from app import cloud
    calls = []
    monkeypatch.setattr(cloud, "_http", lambda: _FakeHttp(calls))
    f = tmp_path / "x"
    f.write_bytes(b"01")
    tok = {"access_token": "a", "expires": time.time() + 3600}
    cloud.CloudTarget({"type": "cloud", "provider": "onedrive", "token": {**tok, "app": True}}).put(f, "s 1.zip")
    cloud.CloudTarget({"type": "cloud", "provider": "onedrive", "token": tok}).put(f, "s 1.zip")
    urls = [c[1] for c in calls if c[1].endswith("createUploadSession")]
    assert urls[0] == cloud.GRAPH + "/me/drive/special/approot:/s%201.zip:/createUploadSession"
    assert urls[1] == cloud.GRAPH + "/me/drive/root:/Laterna/s%201.zip:/createUploadSession"  # ältere Anmeldung bleibt beim alten Ordner
    t = cloud.CloudTarget({"type": "cloud", "provider": "onedrive", "token": {**tok, "app": True}})
    assert t._od_children() == cloud.GRAPH + "/me/drive/special/approot/children"


def test_onedrive_refresh_keeps_the_scope_of_the_login(monkeypatch):
    from app import cloud
    sent = []

    class H(_FakeHttp):
        def post(self, url, content=None, json=None, data=None, headers=None, params=None):
            sent.append(data)
            return _Resp({"access_token": "n"})
    monkeypatch.setattr(cloud, "_http", lambda: H([]))
    new = cloud.refresh("onedrive", {"refresh_token": "r", "app": True})
    cloud.refresh("onedrive", {"refresh_token": "r"})
    assert sent[0]["scope"] == cloud.MS_SCOPE and "Files.ReadWrite.AppFolder" in cloud.MS_SCOPE
    assert sent[1]["scope"] == cloud.MS_SCOPE_OLD
    assert new["app"] is True and new["refresh_token"] == "r"


def test_account_name_from_id_token():
    import base64 as b64
    from app import cloud
    payload = b64.urlsafe_b64encode(json.dumps({"preferred_username": "konto@example.org"}).encode()).rstrip(b"=").decode()
    assert cloud._id_name(f"x.{payload}.y") == "konto@example.org"
    assert cloud._id_name(None) == "" and cloud._id_name("kaputt") == ""
    assert cloud.available()["onedrive"]["builtin"] is True


def test_google_needs_the_project_secret_from_the_build(monkeypatch):
    from app import cloud
    cid = cloud.BUILTIN["gdrive"][0]
    monkeypatch.delenv("LATERNA_GDRIVE_CLIENT_ID", raising=False)
    monkeypatch.setitem(cloud.BUILTIN, "gdrive", (cid, ""))
    assert cloud.client("gdrive") == ("", "") and cloud.available()["gdrive"]["builtin"] is False
    monkeypatch.setitem(cloud.BUILTIN, "gdrive", (cid, "geheim"))
    assert cloud.client("gdrive") == (cid, "geheim") and cloud.available()["gdrive"]["builtin"] is True
    assert cloud.client("gdrive", {"client_id": "eigene", "client_secret": "s"}) == ("eigene", "s")


def test_built_secret_file(monkeypatch, tmp_path):
    from app import cloud
    f = tmp_path / "cloud.py"
    monkeypatch.setattr(cloud, "__file__", str(f))
    assert cloud._built_secret("gdrive_secret") == ""
    (tmp_path / "cloud_builtin.json").write_text('{"gdrive_secret": " s1 "}', "utf-8")
    assert cloud._built_secret("gdrive_secret") == "s1"


def test_dropbox_login_needs_no_secret_and_no_redirect(monkeypatch):
    import urllib.parse
    from app import cloud
    monkeypatch.delenv("LATERNA_DROPBOX_APP_KEY", raising=False)
    assert cloud.available()["dropbox"]["builtin"] is True
    r = cloud.start_login("dropbox")
    q = dict(urllib.parse.parse_qsl(r["auth_url"].split("?", 1)[1]))
    assert q["client_id"] == cloud.BUILTIN["dropbox"][0] and q["code_challenge_method"] == "S256" and q["token_access_type"] == "offline"
    assert "redirect_uri" not in q and "client_secret" not in r["auth_url"]


def test_backup_reports_progress_in_bytes_for_every_step(monkeypatch, tmp_path):
    seen = []
    orig = backup._set
    monkeypatch.setattr(backup, "_set", lambda **kw: (seen.append(dict(kw)), orig(**kw)))
    monkeypatch.setattr(backup, "password", lambda: "pw")
    dest = tmp_path / "ziel"
    db.set_setting("backup", json.dumps({"keep": 3, "parts": ["settings"], "target": {"type": "folder", "path": str(dest)}}))
    r = backup.run_backup()
    assert (dest / r["name"]).stat().st_size == r["size"]
    steps = [s for s in seen if "step" in s]
    assert [s["phase"] for s in steps if s.get("phase")][-1] == 3 and steps[0]["phases"] == 3
    assert any(s["step"] == "Wird verschlüsselt" and s["phase"] == 2 for s in steps)
    up = [s for s in seen if "step" not in s and "done" in s]  # Fortschritt beim Hochladen
    assert up and up[-1]["done"] == up[-1]["total"] == r["size"]
    assert all(s.get("unit", "bytes") == "bytes" for s in steps if s.get("total"))
    db.set_setting("backup", "{}")


def test_upload_reader_counts_and_streams(tmp_path):
    f = tmp_path / "x"
    f.write_bytes(b"a" * (backup.CHUNK + 5))
    got = []
    with open(f, "rb") as fh:
        data = b"".join(backup._Reader(fh, f.stat().st_size, lambda d, n: got.append((d, n))))
    assert len(data) == backup.CHUNK + 5 and got[-1] == (backup.CHUNK + 5, backup.CHUNK + 5)


def test_backup_name_tells_automatic_from_manual(monkeypatch, tmp_path):
    monkeypatch.setattr(backup, "password", lambda: "")
    dest = tmp_path / "ziel"
    db.set_setting("backup", json.dumps({"keep": 5, "parts": ["settings"], "target": {"type": "folder", "path": str(dest)}}))
    hand = backup.run_backup()["name"]
    time.sleep(1.1)
    db.set_setting("backup_last", "{}")
    monkeypatch.setattr(backup, "due", lambda s=None: True)
    auto = backup.run_scheduled()
    assert hand.endswith("-manuell.laterna") and auto.endswith("-auto.laterna")
    assert backup.kind_of(hand) == "manual" and backup.kind_of(auto) == "auto"
    assert backup.kind_of("laterna-backup-20261226-020056.laterna") == ""  # ältere Sicherungen: unbekannt
    assert json.loads(db.get_setting("backup_last"))["kind"] == "auto"
    assert {x["name"] for x in backup.target().list()} == {hand, auto}
    db.set_setting("backup", "{}")


def test_next_run_wartung_und_feste_uhrzeit(monkeypatch):
    import datetime as dt
    import json
    from app import backup, db
    last = dt.datetime(2026, 1, 10, 0, 2).timestamp()  # von Hand kurz nach Mitternacht
    monkeypatch.setattr(db, "get_setting", lambda k, *a: json.dumps({"at": last}) if k == "backup_last" else None)
    monkeypatch.setattr(backup, "_maint_start", lambda: 2)
    now = dt.datetime(2026, 1, 10, 12, 0).timestamp()
    s = {"auto": True, "every_days": 3, "at": ""}
    assert dt.datetime.fromtimestamp(backup.next_run(s, now)) == dt.datetime(2026, 1, 13, 2, 0)
    assert dt.datetime.fromtimestamp(backup.next_run({**s, "at": "23:30"}, now)) == dt.datetime(2026, 1, 12, 23, 30)
    assert backup.next_run({**s, "auto": False}, now) == 0
