"""Episode mapping for children's shows (T.O.T.S.): titles Sonarr put into file names when renaming, half-hour files
against 11-minute TMDB episodes, and the names of double episodes.

Run: docker run --rm -v "$PWD:/src" -w /src --entrypoint sh laterna:dev -c "pip install -q pytest && python -m pytest -q tests"
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import arr, db, metadata  # noqa: E402

# ---------------------------------------------------------------- point 1: title from Sonarr or from the release


def test_release_without_title_means_sonarr_claimed_it():
    assert metadata._release_title("t.o.t.s.s01e02.german.dl.1080p.web.h264-GRP") == ""
    assert metadata._sonarr_claimed("t.o.t.s.s01e02.german.dl.1080p.web.h264-GRP")
    assert metadata._sonarr_claimed("Show.S01E02.REAL.GERMAN.DL.1080p.WEB.h264-GRP")
    # originalFilePath instead of sceneName: a path with an extension
    assert metadata._sonarr_claimed("/downloads/T.O.T.S.S01.GERMAN.DL/t.o.t.s.s01e02.german.dl.1080p.web.h264-GRP.mkv")


def test_release_with_title_is_evidence():
    assert metadata._release_title("Paw.Patrol.S01E01.Pups.Make.a.Splash.German.DL.720p.WEB.x264-GRP") == "pups make splash"
    assert not metadata._sonarr_claimed("Paw.Patrol.S01E01.Pups.Make.a.Splash.German.DL.720p.WEB.x264-GRP")
    assert not metadata._sonarr_claimed("Doctor.Who.S03E09.The.Myth.Makers.Horse.of.Destruction.DVDRip.x264")
    # sceneName without extension: the last word stays
    assert metadata._release_title("Baby.Shark.S01E01.Baby.Shark.Dance.Party") == "baby shark dance party"


def test_without_sonarr_name_title_counts_as_before():
    assert not metadata._sonarr_claimed(None)
    assert not metadata._sonarr_claimed("")


# ---------------------------------------------------------------- point 2: runtime rule


def _rows(durations, ends=None):
    ends = ends or {}
    return [{"episode_number": n, "duration": d, "extra": '{"episode_end": %d}' % ends[n] if n in ends else None}
            for n, d in enumerate(durations, 1)]


def _tmdb(n, runtime=11):
    return {k: {"id": 1000 + k, "episode_number": k, "runtime": runtime, "name": f"Folge {k}"} for k in range(1, n + 1)}


def test_runtime_rule_half_hours():
    pairs, why = metadata._runtime_pairs(_rows([1361] * 4), _tmdb(8))  # 22:41 against 11 minutes
    assert pairs == {1: (1, 2), 2: (3, 4), 3: (5, 6), 4: (7, 8)} and why == ""


def test_runtime_rule_mixed_season_is_left_alone():
    pairs, why = metadata._runtime_pairs(_rows([1361, 1361, 660, 1361]), _tmdb(8))
    assert pairs is None and "3 von 4" in why


def test_runtime_rule_needs_twice_as_many_tmdb_episodes():
    pairs, why = metadata._runtime_pairs(_rows([1361] * 4), _tmdb(9))  # Curious George: out of order, other count
    assert pairs is None and "TMDB hat 9" in why


def test_runtime_rule_not_for_double_episode_files():
    pairs, why = metadata._runtime_pairs(_rows([1361] * 4, ends={1: 2}), _tmdb(8))
    assert pairs is None and why


def test_runtime_rule_silent_for_normal_seasons():
    assert metadata._runtime_pairs(_rows([660] * 8), _tmdb(8)) == (None, "")  # Paw Patrol-like: same length
    assert metadata._runtime_pairs(_rows([1320] * 8), _tmdb(8, 22)) == (None, "")


# ---------------------------------------------------------------- point 3: names of double episodes


def test_join_names_first_name_already_holds_both():
    e1 = {"id": 1, "name": "Ein anhängliches Kätzchen / Ein Wal hebt ab"}
    e2 = {"id": 2, "name": "Folge 2"}  # German only "Folge 2", shown in English
    assert metadata._join_names([(e1["name"], e1), ("Whale, Hello There", e2)]) == "Ein anhängliches Kätzchen / Ein Wal hebt ab"


def test_join_names_appends_real_second_title():
    e1, e2 = {"id": 1, "name": "Panda-Chaos"}, {"id": 2, "name": "Folge 4"}
    assert metadata._join_names([("Panda-Chaos", e1), ("A Stinky Situation", e2)]) == "Panda-Chaos / A Stinky Situation"
    # two-story first name, but the next one has a German title of its own that is not in it: append
    a, b = {"id": 1, "name": "A / B"}, {"id": 2, "name": "C"}
    assert metadata._join_names([("A / B", a), ("C", b)]) == "A / B / C"
    assert metadata._join_names([("A", a), ("A", a)]) == "A"


# ---------------------------------------------------------------- whole plan with a fake TMDB / Sonarr

TOTS_DE = {1: "Ein anhängliches Kätzchen / Ein Wal hebt ab", 2: "Folge 2", 3: "Panda-Chaos", 4: "Folge 4",
           5: "Folge 5", 6: "Folge 6", 7: "Folge 7", 8: "Folge 8"}
TOTS_EN = {1: "Kitten Caboodle", 2: "Whale, Hello There", 3: "Panda Excess", 4: "A Stinky Situation",
           5: "Freddy's Big Mess", 6: "Lost and Found", 7: "Mia Goes to School", 8: "Adventures in Tigersitting"}


def _season(de, en, runtime):
    def build(names):
        return {"episodes": [{"id": 5000 + n, "episode_number": n, "season_number": 1, "name": nm, "overview": "",
                              "runtime": runtime, "air_date": "2019-06-01"} for n, nm in names.items()]}
    return {"de": build(de), "en": build(en)}


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _setup_show(monkeypatch, title, files, durations, de, en, runtime, sonarr_eps=None, originals=None):
    now = int(time.time())
    lib = db.q1("SELECT id FROM libraries LIMIT 1")
    if not lib:
        db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES ('Serien', 'tv', '/x', ?)", (now,))
        lib = db.q1("SELECT id FROM libraries LIMIT 1")

    def ins(**k):
        k = {"library_id": lib["id"], "sort_title": k.get("title", ""), "added_at": now, "updated_at": now, **k}
        db.ex(f"INSERT INTO items ({','.join(k)}) VALUES ({','.join('?' * len(k))})", tuple(k.values()))
        return db.q1("SELECT MAX(id) AS i FROM items")["i"]
    from app.scanner import parse_episode, parse_episode_end
    show_id = ins(type="show", title=title, folder=f"/x/{title}")
    season_id = ins(type="season", title="Staffel 1", parent_id=show_id, season_number=1)
    for f, dur in zip(files, durations):
        _, n, t = parse_episode(f)
        end = parse_episode_end(f)
        ins(type="episode", title=t, parent_id=season_id, season_number=1, episode_number=n, duration=dur,
            path=f"/x/{title}/Season 01/{f}", extra='{"episode_end": %d}' % end if end else None)
    data = _season(de, en, runtime)

    def fake_get(client, path, lang=None, **params):
        if path.endswith("/season/1"):
            return data["en" if lang == "en-US" else "de"]
        return None
    monkeypatch.setattr(metadata, "_get", fake_get)
    monkeypatch.setattr(arr, "sonarr_episodes", lambda show: sonarr_eps or {})
    monkeypatch.setattr(arr, "sonarr_original_names", lambda show: originals or {})
    show = db.q1("SELECT * FROM items WHERE id = ?", (show_id,))
    seasons = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'season'", (show_id,))
    d = {"id": 91433, "seasons": [{"season_number": 1, "episode_count": len(de)}]}
    plan = metadata._episode_plan(None, show, d, seasons, False, {}, None)
    # TMDB episode as its number (id 5000 + n): split TMDB episodes (Paw Patrol) are renumbered, their id stays
    return {ep["episode_number"]: (e["id"] - 5000 if isinstance(e.get("id"), int) else e.get("id"), name) for ep, e, name in plan["episodes"]}, plan


def _sonarr(titles):
    return {(1, n): {"id": f"sonarr:{n}", "title": t, "overview": None, "air_date": None, "still_url": None} for n, t in titles.items()}


TOTS_FILES = ["Tiny Ones Transport Service - S01E01 - Kitten Caboodle WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E02 - Whale, Hello There WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E03 - Panda Excess WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E04 - A Stinky Situation WEBDL-1080p.mkv"]


def test_tots_before_correction_half_hours_by_runtime(monkeypatch):
    originals = {f.lower(): f"t.o.t.s.s01e{n:02d}.german.dl.1080p.web.h264-GRP" for n, f in enumerate(TOTS_FILES, 1)}
    got, plan = _setup_show(monkeypatch, "TOTS A", TOTS_FILES, [1361] * 4, TOTS_DE, TOTS_EN, 11,
                            sonarr_eps=_sonarr({n: TOTS_EN[n] for n in range(1, 5)}), originals=originals)
    assert plan["claimed"] == 4
    assert got[1] == (1, "Ein anhängliches Kätzchen / Ein Wal hebt ab")
    assert got[2] == (3, "Panda-Chaos / A Stinky Situation")  # not "Whale, Hello There"
    assert got[3] == (5, "Freddy's Big Mess / Lost and Found")
    assert got[4] == (7, "Mia Goes to School / Adventures in Tigersitting")


def test_tots_before_correction_without_sonarr_as_before(monkeypatch):
    # no original names: the file name's title counts as before (mapped by title)
    got, plan = _setup_show(monkeypatch, "TOTS B", TOTS_FILES, [1361] * 4, TOTS_DE, TOTS_EN, 11)
    assert plan["claimed"] == 0 and plan["by_runtime"] == 0
    assert got[2][0] == 2  # TMDB E02 by its title, as before


TOTS_FIXED = ["Tiny Ones Transport Service - S01E01-E02 - Kitten Caboodle + Whale, Hello There WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E03-E04 - Panda Excess + A Stinky Situation WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E05-E06 - Freddy's Big Mess + Lost and Found WEBDL-1080p.mkv",
              "Tiny Ones Transport Service - S01E07-E08 - Mia Goes to School + Adventures in Tigersitting WEBDL-1080p.mkv"]


@pytest.mark.parametrize("with_sonarr", [True, False])
def test_tots_after_correction_double_episodes(monkeypatch, with_sonarr):
    originals = {f.lower(): f"t.o.t.s.s01e{n:02d}.german.dl.1080p.web.h264-GRP" for n, f in enumerate(TOTS_FIXED, 1)}
    got, plan = _setup_show(monkeypatch, f"TOTS C{with_sonarr}", TOTS_FIXED, [1361] * 4, TOTS_DE, TOTS_EN, 11,
                            sonarr_eps=_sonarr(TOTS_EN) if with_sonarr else None, originals=originals if with_sonarr else None)
    assert plan["by_runtime"] == 0
    assert got[1] == (1, "Ein anhängliches Kätzchen / Ein Wal hebt ab")
    assert got[3] == (3, "Panda-Chaos / A Stinky Situation")
    assert got[7] == (7, "Mia Goes to School / Adventures in Tigersitting")


PAW_DE = {1: "Die Hundestaffel macht eine Wasserrettung / Das Herbstfest", 2: "Rettung für den Zug / Pup Pup Boogie"}
PAW_EN = {1: "Pups Make a Splash / Pups Fall Festival", 2: "Pups Save a Train / Pup Pup Boogie"}
PAW_FILES = ["Paw Patrol - S01E01 - Pups Make a Splash WEBDL-720p.mkv", "Paw Patrol - S01E02 - Pups Fall Festival WEBDL-720p.mkv",
             "Paw Patrol - S01E03 - Pups Save a Train WEBDL-720p.mkv", "Paw Patrol - S01E04 - Pup Pup Boogie WEBDL-720p.mkv"]


@pytest.mark.parametrize("with_sonarr", [True, False])
def test_paw_patrol_release_titles_unchanged(monkeypatch, with_sonarr):
    originals = {f.lower(): f.replace(" - ", ".").replace(" ", ".").replace("WEBDL-720p.mkv", "German.720p.WEB.x264-GRP") for f in PAW_FILES}
    got, plan = _setup_show(monkeypatch, f"Paw {with_sonarr}", PAW_FILES, [660] * 4, PAW_DE, PAW_EN, 22,
                            sonarr_eps=_sonarr({1: "Pups Make a Splash", 2: "Pups Fall Festival", 3: "Pups Save a Train", 4: "Pup Pup Boogie"}) if with_sonarr else None,
                            originals=originals if with_sonarr else None)
    assert plan["claimed"] == 0 and plan["by_runtime"] == 0
    assert got[1] == (1, "Die Hundestaffel macht eine Wasserrettung")
    assert got[2] == (1, "Das Herbstfest")
    assert got[3] == (2, "Rettung für den Zug")
    assert got[4] == (2, "Pup Pup Boogie")


def test_mixed_season_by_number_and_logged(monkeypatch, caplog):
    originals = {f.lower(): f"t.o.t.s.s01e{n:02d}.german.dl.1080p.web.h264-GRP" for n, f in enumerate(TOTS_FILES, 1)}
    with caplog.at_level("INFO", logger="laterna.metadata"):
        got, plan = _setup_show(monkeypatch, "TOTS mixed", TOTS_FILES, [1361, 1361, 660, 1361], TOTS_DE, TOTS_EN, 11,
                                sonarr_eps=_sonarr({n: TOTS_EN[n] for n in range(1, 5)}), originals=originals)
    assert plan["by_runtime"] == 0
    assert got[2][0] == 2  # by number, not renamed into a pair
    assert any("Laufzeit-Regel" in r.getMessage() for r in caplog.records)


def test_sonarr_fallback_prefers_local_tvdb_title_without_number(monkeypatch):
    """TMDB lacks episodes 2 and 3: TheTVDB's data via Sonarr (English, "Trip (#12)"), the German title from TheTVDB's
    web site where it has one, always without the appended "(#nr)"."""
    from app import tvdbweb
    files = ["Kinderstunde - S01E01 - Anfang WEBDL-720p.mkv", "Kinderstunde - S01E02 - Trip (#12) WEBDL-720p.mkv",
             "Kinderstunde - S01E03 - Rain (#13) WEBDL-720p.mkv"]
    sonarr = {(1, 2): {"id": "sonarr:2", "title": "Trip (#12)", "overview": "en text", "air_date": None, "still_url": None},
              (1, 3): {"id": "sonarr:3", "title": "Rain (#13)", "overview": None, "air_date": None, "still_url": None}}
    web = {2: {"title": "Der Ausflug (#12)", "overview": "de Text", "still_url": "https://img.example/2.jpg"},
           3: {"title": "(#13)", "overview": None, "still_url": None}}  # no German title at TheTVDB
    asked = []

    def fake_episode(tvdb_id, season, number, language, translate=True):
        asked.append((tvdb_id, season, number))
        return web.get(number)
    monkeypatch.setattr(arr, "_maps", lambda: {"series": {arr._norm("Kinderstunde"): {"tvdbId": 4711}}})
    monkeypatch.setattr(tvdbweb, "episode", fake_episode)
    got, plan = _setup_show(monkeypatch, "Kinderstunde", files, [600] * 3, {1: "Anfang"}, {1: "Beginning"}, 10, sonarr_eps=sonarr)
    assert got[2] == ("sonarr:2", "Der Ausflug") and got[3] == ("sonarr:3", "Rain"), got
    e2 = next(e for ep, e, name in plan["episodes"] if ep["episode_number"] == 2)
    assert e2["overview"] == "de Text" and e2["still_url"] == "https://img.example/2.jpg"
    assert (4711, 1, 2) in asked


def test_clean_title_only_trailing_number():
    from app import tvdbweb
    assert tvdbweb.clean_title("Der Ausflug (#12)") == "Der Ausflug"
    assert tvdbweb.clean_title("Im Zoo (#1234) ") == "Im Zoo"
    assert tvdbweb.clean_title("Der #1 Hit (Teil 2)") == "Der #1 Hit (Teil 2)"
    assert tvdbweb.clean_title("Wir sind #1") == "Wir sind #1"


def test_tba_is_no_title(monkeypatch):
    """Sonarr/TheTVDB write "TBA" until an episode has a title: then TheTVDB's site in the library's language, else the
    file name's title, else "Folge <n>" - never "TBA"."""
    from app import tvdbweb
    files = ["Kinderzimmer - S01E01 - Anfang WEBDL-720p.mkv", "Kinderzimmer - S01E02 - TBA WEBDL-720p.mkv",
             "Kinderzimmer - S01E03 - TBA WEBDL-720p.mkv", "Kinderzimmer - S01E04 - Im Schnee (#7) WEBDL-720p.mkv"]
    sonarr = {(1, n): {"id": f"sonarr:{n}", "title": "TBA", "overview": None, "air_date": None, "still_url": None} for n in (2, 3, 4)}
    sonarr[(1, 1)] = {"id": "sonarr:1", "title": "Beginning", "overview": "en text", "air_date": None, "still_url": None}
    web = {1: {"title": "Anfang", "overview": "Anfangstext", "still_url": None}, 2: {"title": "Der Ausflug", "overview": "de Text", "still_url": None}}
    monkeypatch.setattr(arr, "_maps", lambda: {"series": {arr._norm("Kinderzimmer"): {"tvdbId": 4712}}})
    monkeypatch.setattr(tvdbweb, "episode", lambda tvdb_id, season, number, language, translate=True: web.get(number))
    # TMDB knows episodes 1 and 9 only (one alone would look like a merged double episode)
    got, plan = _setup_show(monkeypatch, "Kinderzimmer", files, [600] * 4, {1: "Anfang", 9: "Neun"}, {1: "Beginning", 9: "Nine"}, 10,
                            sonarr_eps=sonarr)
    assert got[2] == ("sonarr:2", "Der Ausflug") and got[3] == ("sonarr:3", "Folge 3") and got[4] == ("sonarr:4", "Im Schnee"), got
    # TMDB has episode 1 without German text: TheTVDB's German one comes before Sonarr's English one
    e1 = next(e for ep, e, name in plan["episodes"] if ep["episode_number"] == 1)
    assert got[1][0] == 1 and e1["overview"] == "Anfangstext" and plan["tvdb_text"] == 1


def test_placeholder_titles():
    from app import tvdbweb
    for t in ("TBA", "tbd", "", None, "Episode 12", "Folge 3", "(#300)", "TBA (#12)"):
        assert not tvdbweb.usable(t), t
    for t in ("Fernrohr", "Der Ausflug (#12)", "Tabaluga", "Wir sind #1"):
        assert tvdbweb.usable(t), t
    assert metadata._file_display_title("/x/Show - S22E05 - Im Garten WEBDL-1080p.mkv") == "Im Garten"
    assert metadata._file_display_title("/x/Show - S04E02 - Quiz (#97) WEBDL-1080p.mkv") == "Quiz"
    assert metadata._file_display_title("/x/Show - S07E04 - TBA WEBDL-1080p.mkv") == ""
    assert metadata._no_title_left(None, "/x/Show - S07E04 - TBA WEBDL-1080p.mkv", "TBA", number=4) == "Folge 4"


def test_scanner_drops_tba_and_running_number():
    from app.scanner import parse_episode
    assert parse_episode("Show - S07E04 - TBA WEBDL-1080p.mkv") == (7, 4, "Episode 4")
    assert parse_episode("Show - S04E02 - Quiz (#97) WEBDL-1080p.mkv") == (4, 2, "Quiz")
# ---------------------------------------------------------------- release counts stories like TheTVDB

def test_release_with_double_episodes_trusts_sonarr_titles(monkeypatch):
    """The release names hold E01E02 themselves; TMDB has the stories in another order, lacks one: title and text of both."""
    from app import tvdbweb
    files = ["Ritterin - S01E01-E02 - The Concert + The Game WEBDL-1080p.mkv", "Ritterin - S01E03-E04 - Sleepy Dragons + Hide Well WEBDL-1080p.mkv",
             "Ritterin - S01E05-E06 - Lost Story + Another Lost One WEBDL-1080p.mkv"]
    originals = {f.lower(): f"Ritterin.S01E{n:02d}E{n + 1:02d}.GERMAN.DL.1080p.WEB.H264-GRP" for f, n in zip(files, (1, 3, 5))}
    en = {1: "Sleepy Dragons", 2: "Hide Well", 3: "The Concert", 4: "The Game"}
    titles = {1: "The Concert", 2: "The Game", 3: "Sleepy Dragons", 4: "Hide Well", 5: "Lost Story", 6: "Another Lost One"}
    sonarr = {k: {**v, "overview": f"Text {k[1]}"} for k, v in _sonarr(titles).items()}
    monkeypatch.setattr(tvdbweb, "episode", lambda *a, **k: None)
    got, plan = _setup_show(monkeypatch, "Ritterin", files, [1360] * 3, {n: f"Folge {n}" for n in en}, en, None, sonarr_eps=sonarr, originals=originals)
    assert plan["claimed"] == 0
    assert got == {1: (3, "The Concert / The Game"), 3: (1, "Sleepy Dragons / Hide Well"), 5: ("sonarr:5", "Lost Story / Another Lost One")}
    assert {ep["episode_number"]: e["overview"] for ep, e, _ in plan["episodes"]} == {1: "Text 1 / Text 2", 3: "Text 3 / Text 4", 5: "Text 5 / Text 6"}


def test_join_texts():
    assert metadata._join_texts(["A", "B"]) == "A / B" and metadata._join_texts(["A", "A", None]) == "A" and metadata._join_texts([None, ""]) is None
