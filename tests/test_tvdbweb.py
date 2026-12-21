"""TheTVDB's public web site as a source of episode titles in the library's language (app/tvdbweb.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import tvdbweb  # noqa: E402

SERIES = '<ul><li class="list-group-item clearfix"><strong>Original Language</strong> <span>{lang}</span></li></ul>'
LIST = """<h3 class="mt-4"><a href="/series/kinderstunde/seasons/official/4">Season 4</a></h3>
<ul class="list-group">
  <li class="list-group-item">
    <h4 class="list-group-item-heading"><span class="text-muted episode-label">S04E02</span>
      <a href="/series/kinderstunde/episodes/111">
          {t2}
      </a></h4>
    <ul class="list-inline text-muted"><li>May 4, 2010</li><li>Sender</li></ul>
    <div class="list-group-item-text"><div class="row"><div class="col-xs-9"><p>{o2}</p></div>
      <div class="col-xs-3"><img data-src="https://artworks.thetvdb.com/banners/episodes/1/111.jpg" class="lazy"></div></div></div>
  </li>
  <li class="list-group-item">
    <h4 class="list-group-item-heading"><span class="text-muted episode-label">S04E03</span>
      <a href="/series/kinderstunde/episodes/112">Ohne Text (#13)</a></h4>
    <ul class="list-inline text-muted"><li>May 5, 2010</li></ul>
  </li>
</ul>"""
EPISODE = """<div class="change_translation_text" data-language="deu" data-title="Der Ausflug (#12)">
  <p>Heute geht&#039;s um &Uuml;berraschungen.</p></div>
<div class="change_translation_text" data-language="eng" data-title="Trip (#12)" style="display:none"><p></p></div>"""


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(tvdbweb, "CACHE_DIR", tmp_path)
    tvdbweb._series.clear()
    tvdbweb._episodes.clear()
    monkeypatch.setattr(tvdbweb, "_failed_at", 0.0)
    pages, calls = {}, []

    def fake_get(url):
        calls.append(url)
        if url.endswith("/dereferrer/series/42") and "series" in pages:
            return "https://thetvdb.com/series/kinderstunde", pages["series"]
        if url in pages:
            return url, pages[url]
        raise OSError("404")
    monkeypatch.setattr(tvdbweb, "_get", fake_get)
    return pages, calls


def test_list_in_library_language(site):
    pages, calls = site
    pages["series"] = SERIES.format(lang="German")
    pages["https://thetvdb.com/series/kinderstunde/allseasons/official"] = LIST.format(t2="Der Ausflug (#12)", o2="Anna &amp; Ren&eacute;")
    e = tvdbweb.episode(42, 4, 2, "de-DE")
    assert e == {"title": "Der Ausflug (#12)", "overview": "Anna & René", "still_url": "https://artworks.thetvdb.com/banners/episodes/1/111.jpg"}
    e3 = tvdbweb.episode(42, 4, 3, "de-DE")
    assert e3["title"] == "Ohne Text (#13)" and e3["overview"] is None and e3["still_url"] is None
    # cached: series page and list once; for the episode without text its own page was asked (not there)
    assert len(calls) == 3


def test_other_original_language_uses_episode_translation(site):
    pages, calls = site
    pages["series"] = SERIES.format(lang="English")
    pages["https://thetvdb.com/series/kinderstunde/allseasons/official"] = LIST.format(t2="Trip (#12)", o2="english")
    pages["https://thetvdb.com/series/kinderstunde/episodes/111"] = EPISODE
    e = tvdbweb.episode(42, 4, 2, "de-DE")
    assert e["title"] == "Der Ausflug (#12)" and e["overview"] == "Heute geht's um Überraschungen."
    assert tvdbweb.episode(42, 4, 2, "fr-FR")["title"] is None  # no French translation: Sonarr's title stays


def test_site_down_gives_none_and_is_not_asked_again(site):
    pages, calls = site  # nothing there: the series page fails
    assert tvdbweb.episode(42, 4, 2, "de-DE") is None
    assert tvdbweb.episode(42, 4, 3, "de-DE") is None
    assert len(calls) == 1


SPECIALS = """<table class="table"><tbody>
  <tr>
    <td>S00E13</td>
    <td>
      <a href="/series/kinderstunde/episodes/913">
          Wer bringt den Schnee?
      </a>
      <div></div>
    </td>
    <td><div>December 6, 2016</div></td>
  </tr>
  <tr>
    <td>S00E204</td>
    <td><a href="/series/kinderstunde/episodes/914">Basteln mit Papier</a></td>
  </tr>
</tbody></table>"""


def test_specials_table_and_text_from_episode_page(site):
    pages, _calls = site
    pages["series"] = SERIES.format(lang="German")
    pages["https://thetvdb.com/series/kinderstunde/allseasons/official"] = LIST.format(t2="Der Ausflug", o2="x")
    pages["https://thetvdb.com/series/kinderstunde/seasons/official/0"] = SPECIALS
    pages["https://thetvdb.com/series/kinderstunde/episodes/913"] = '<div class="change_translation_text" data-language="deu" data-title="Wer bringt den Schnee?"><p>Nikolaus.</p></div>'
    pages["https://thetvdb.com/series/kinderstunde/episodes/914"] = (
        '<div class="change_translation_text" data-language="deu" data-title="Basteln mit Papier"><p>Basteln.</p></div>')
    assert tvdbweb.episode(42, 0, 13, "de-DE")["title"] == "Wer bringt den Schnee?"
    e = tvdbweb.episode(42, 0, 204, "de-DE")
    assert e["title"] == "Basteln mit Papier" and e["overview"] == "Basteln."


def test_disk_cache_survives_restart(site):
    pages, calls = site
    pages["series"] = SERIES.format(lang="German")
    pages["https://thetvdb.com/series/kinderstunde/allseasons/official"] = LIST.format(t2="Der Ausflug", o2="Text")
    assert tvdbweb.episode(42, 4, 2, "de-DE")["title"] == "Der Ausflug"
    n = len(calls)
    tvdbweb._series.clear()  # like a restart of Laterna: only the files are left
    tvdbweb._episodes.clear()
    assert tvdbweb.episode(42, 4, 2, "de-DE")["overview"] == "Text"
    assert len(calls) == n
