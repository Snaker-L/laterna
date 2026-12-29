from app import arr


def test_artwork_aus_sonarr_und_radarr(monkeypatch):
    img = lambda kind, url: {"coverType": kind, "url": "/MediaCover/1/x.jpg", "remoteUrl": url}  # noqa: E731
    maps = {
        "series": {"beispielserie": {"images": [img("poster", "https://bilder.example/p.jpg"), img("fanart", "https://bilder.example/f.jpg")],
                                     "seasons": [{"seasonNumber": 1, "images": [img("poster", "https://bilder.example/s1.jpg")]},
                                                 {"seasonNumber": 2, "images": []}]}},
        "movies": {"beispielfilm 2020": {"images": [img("poster", "https://bilder.example/m.jpg"), {"coverType": "fanart", "url": "/MediaCover/2/f.jpg"}]}},
    }
    monkeypatch.setattr(arr, "_maps", lambda: maps)
    monkeypatch.setattr(arr, "_norm", lambda s: s.lower())
    show = arr.artwork({"type": "show", "folder": "/medien/Serien/Beispielserie"})
    assert show == {"poster": "https://bilder.example/p.jpg", "backdrop": "https://bilder.example/f.jpg", "seasons": {1: "https://bilder.example/s1.jpg"}}
    film = arr.artwork({"type": "movie", "path": "/medien/Filme/Beispielfilm 2020/film.mkv"})
    assert film["poster"] == "https://bilder.example/m.jpg" and film["backdrop"] is None  # ohne öffentliche Adresse: nichts
    assert arr.artwork({"type": "movie", "path": "/medien/Filme/Unbekannt/x.mkv"}) == {}
    assert arr.artwork({"type": "episode"}) == {}
