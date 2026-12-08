import laakehaku
from laakehaku import Package, Pharmacy, main


def ph(name, stock):
    return Pharmacy(name, stock, 1.0, "Katu 1", True, "Avoinna nyt", "09:00 - 18:00", "010")


def _setup(monkeypatch, packages, stock_by_vnr):
    monkeypatch.setattr(laakehaku, "fetch_search_results", lambda s, q: packages)
    monkeypatch.setattr(laakehaku, "fetch_interchangeables", lambda s, vnr: [])
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", lambda s, vnr, lat, lng: stock_by_vnr[vnr])


def test_main_reports_every_matching_package_even_when_many(monkeypatch, capsys):
    packages = [Package(f"X kapseli {i} mg 30 fol (Y)", f"{i:06d}", "Reseptilääke") for i in range(11)]
    _setup(monkeypatch, packages, {p.vnr: [ph("Apteekki", "Kyllä")] for p in packages})
    assert main(["x"]) == 0
    assert capsys.readouterr().out.count("Vnr ") == 11


def test_default_shows_only_in_stock_rows_and_skips_packages_with_none(monkeypatch, capsys):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R"), Package("X 20 mg 30 fol (Y)", "000002", "R")]
    _setup(monkeypatch, packages, {
        "000001": [ph("Ei-apteekki", "Ei"), ph("Tieto-apteekki", "Ei tietoa")],
        "000002": [ph("On-apteekki", "Kyllä"), ph("Ei-apteekki", "Ei")],
    })
    assert main(["x"]) == 0
    out = capsys.readouterr().out
    assert "000002" in out
    assert "On-apteekki" in out
    assert "Ei-apteekki" not in out
    assert "000001" not in out.split("Ei varastossa")[0]
    assert "1 pakkaus" in out  # yhteenveto: 1 pakkaus ei varastossa missään


def test_kaikki_flag_shows_every_row_and_package(monkeypatch, capsys):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R"), Package("X 20 mg 30 fol (Y)", "000002", "R")]
    _setup(monkeypatch, packages, {
        "000001": [ph("Ei-apteekki", "Ei")],
        "000002": [ph("On-apteekki", "Kyllä"), ph("Ei-apteekki", "Ei")],
    })
    assert main(["x", "--kaikki"]) == 0
    out = capsys.readouterr().out
    assert out.count("Vnr ") == 2
    assert out.count("Ei-apteekki") == 2


class _FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


class _FakeSession:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return _FakeResp(self.data)

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append((url, data, headers))
        return _FakeResp(self.data)


def test_geocode_returns_coordinates_and_name():
    s = _FakeSession([{"lat": "62.2416720", "lon": "25.7495806", "display_name": "Jyväskylä, Keski-Suomi, Suomi"}])
    lat, lng, name = laakehaku.geocode(s, "jyväskylä")
    assert (lat, lng) == (62.241672, 25.7495806)
    assert name.startswith("Jyväskylä")
    url, params = s.calls[0]
    assert "nominatim.openstreetmap.org" in url
    assert params["q"] == "jyväskylä" and params["countrycodes"] == "fi"


def test_geocode_raises_when_place_unknown():
    import pytest

    with pytest.raises(laakehaku.PlaceNotFound):
        laakehaku.geocode(_FakeSession([]), "eiolemassa")


def test_paikka_option_geocodes_and_uses_those_coordinates(monkeypatch, capsys):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R")]
    seen = {}

    def fake_fetch(s, vnr, lat, lng):
        seen["coords"] = (lat, lng)
        return [ph("On-apteekki", "Kyllä")]

    _setup(monkeypatch, packages, {})
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", fake_fetch)
    monkeypatch.setattr(laakehaku, "geocode", lambda s, place: (60.17, 24.94, "Helsinki, Uusimaa, Suomi"))
    assert main(["x", "--paikka", "helsinki"]) == 0
    assert seen["coords"] == (60.17, 24.94)
    assert "Helsinki" in capsys.readouterr().err


def test_unknown_place_exits_with_error(monkeypatch, capsys):
    _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})

    def boom(s, place):
        raise laakehaku.PlaceNotFound(place)

    monkeypatch.setattr(laakehaku, "geocode", boom)
    assert main(["x", "--paikka", "eiolemassa"]) == 1
    assert "eiolemassa" in capsys.readouterr().err


def test_fetch_suggestions_posts_prefix_and_returns_names():
    import json

    s = _FakeSession({"d": ["BURANA", "BURANA-C"]})
    assert laakehaku.fetch_suggestions(s, "bur", 9) == ["BURANA", "BURANA-C"]
    url, data, headers = s.calls[0]
    assert url.endswith("/Taydenna.asmx/Laakelista")
    assert json.loads(data) == {"prefixText": "bur", "count": 9}
    assert headers["Content-Type"].startswith("application/json")


def test_fetch_suggestions_handles_missing_list():
    assert laakehaku.fetch_suggestions(_FakeSession({"d": None}), "zz") == []
    assert laakehaku.fetch_suggestions(_FakeSession({}), "zz") == []
