import laakehaku
import web
from laakehaku import Package, Pharmacy


def ph(name, stock, km=1.0):
    return Pharmacy(name, stock, km, "Katu 1, 40100 JYVÄSKYLÄ", True, "Avoinna nyt", "09:00 - 18:00", "010 123")


def _setup(monkeypatch, packages, stock_by_vnr):
    monkeypatch.setattr(laakehaku, "fetch_search_results", lambda s, q: packages)
    monkeypatch.setattr(laakehaku, "fetch_interchangeables", lambda s, vnr: [])
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", lambda s, vnr, lat, lng: stock_by_vnr[vnr])
    web._clear_caches()
    return web.app.test_client()


def test_index_renders_form():
    r = web.app.test_client().get("/")
    assert r.status_code == 200
    assert 'name="nimi"' in r.get_data(as_text=True)


def test_search_returns_in_stock_rows_and_not_in_stock_packages(monkeypatch):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R"), Package("X 20 mg 30 fol (Y)", "000002", "R")]
    c = _setup(monkeypatch, packages, {
        "000001": [ph("Ei-apteekki", "Ei")],
        "000002": [ph("On-apteekki", "Kyllä", 2.5), ph("Ei-apteekki", "Ei")],
    })
    r = c.get("/api/haku?nimi=x")
    assert r.status_code == 200
    data = r.get_json()
    assert data["location"]["name"] == "Jyväskylän keskusta"
    assert data["package_count"] == 2
    assert [p["package"]["vnr"] for p in data["results"]] == ["000002"]
    assert [p["name"] for p in data["results"][0]["pharmacies"]] == ["On-apteekki"]
    assert [p["vnr"] for p in data["not_in_stock"]] == ["000001"]


def test_kaikki_shows_every_row(monkeypatch):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R")]
    c = _setup(monkeypatch, packages, {"000001": [ph("A", "Kyllä"), ph("B", "Ei"), ph("C", "Ei tietoa")]})
    data = c.get("/api/haku?nimi=x&kaikki=1").get_json()
    assert [p["stock"] for p in data["results"][0]["pharmacies"]] == ["Kyllä", "Ei", "Ei tietoa"]
    assert data["not_in_stock"] == []


def test_missing_name_is_400(monkeypatch):
    c = _setup(monkeypatch, [], {})
    assert c.get("/api/haku").status_code == 400
    assert c.get("/api/haku?nimi=x&km=abc").status_code == 400


def test_no_match_returns_404_with_package_list(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})
    r = c.get("/api/haku?nimi=x&mg=999")
    assert r.status_code == 404
    data = r.get_json()
    assert "täsmää" in data["error"]
    assert data["packages"][0]["vnr"] == "000001"


def test_too_many_packages_asks_to_narrow(monkeypatch):
    packages = [Package(f"X {i} mg 30 fol (Y)", f"{i:06d}", "R") for i in range(web.MAX_PACKAGES + 1)]
    c = _setup(monkeypatch, packages, {})
    r = c.get("/api/haku?nimi=x")
    assert r.status_code == 404
    data = r.get_json()
    assert "Tarkenna" in data["error"]
    # Pakkauslistan sijaan tarjotaan vahvuudet valittaviksi.
    assert data["narrow"]["kentta"] == "mg"
    assert data["narrow"]["vaihtoehdot"][0] == {"arvo": "0 mg", "nimi": "0 mg"}
    assert len(data["narrow"]["vaihtoehdot"]) == web.MAX_PACKAGES + 1


def test_too_many_packages_with_strength_offers_sizes(monkeypatch):
    packages = [Package(f"X 10 mg {i} fol (Y)", f"{i:06d}", "R") for i in range(1, web.MAX_PACKAGES + 2)]
    c = _setup(monkeypatch, packages, {})
    narrow = c.get("/api/haku?nimi=x&mg=10").get_json()["narrow"]
    assert narrow["kentta"] == "koko"
    assert narrow["vaihtoehdot"][0] == {"arvo": "1", "nimi": "1 fol"}


def test_paikka_is_geocoded_and_cached(monkeypatch):
    calls = []

    def fake_geocode(s, place):
        calls.append(place)
        return 60.17, 24.94, "Helsinki, Uusimaa, Suomi"

    seen = {}

    def fake_fetch(s, vnr, lat, lng):
        seen["coords"] = (lat, lng)
        return [ph("A", "Kyllä")]

    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", fake_fetch)
    monkeypatch.setattr(laakehaku, "geocode", fake_geocode)
    data = c.get("/api/haku?nimi=x&paikka=Helsinki").get_json()
    assert seen["coords"] == (60.17, 24.94)
    assert data["location"]["name"].startswith("Helsinki")
    c.get("/api/haku?nimi=x&paikka=helsinki&km=30")
    assert calls == ["Helsinki"]


def test_unknown_place_is_404(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})

    def boom(s, place):
        raise laakehaku.PlaceNotFound(place)

    monkeypatch.setattr(laakehaku, "geocode", boom)
    r = c.get("/api/haku?nimi=x&paikka=eiolemassa")
    assert r.status_code == 404
    assert "eiolemassa" in r.get_json()["error"]


def test_results_are_cached_briefly(monkeypatch):
    n = {"calls": 0}

    def fake_fetch(s, vnr, lat, lng):
        n["calls"] += 1
        return [ph("A", "Kyllä")]

    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", fake_fetch)
    c.get("/api/haku?nimi=x")
    c.get("/api/haku?nimi=X")
    assert n["calls"] == 1


def test_rate_limit(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    monkeypatch.setattr(web._rate_limiter, "per_minute", 2)
    assert c.get("/api/haku?nimi=x&km=1").status_code == 200
    assert c.get("/api/haku?nimi=x&km=2").status_code == 200
    assert c.get("/api/haku?nimi=x&km=3").status_code == 429


def _jkl(name, stock, km=1.0):
    return Pharmacy(name, stock, km, "Katu 1, 40100 JYVÄSKYLÄ", True, "Avoinna nyt", "09:00 - 18:00", "010")


def _hki(name, stock, km=270.0):
    return Pharmacy(name, stock, km, "Katu 2, 00100 HELSINKI", False, "Suljettu", "", "09")


def test_city_filter_shows_every_pharmacy_in_city_and_ignores_radius(monkeypatch):
    rows = [_jkl("A", "Kyllä", 1.0), _jkl("B", "Kyllä", 25.0), _hki("H", "Kyllä")]
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": rows})
    monkeypatch.setattr(laakehaku, "geocode", lambda s, place: (62.24, 25.75, "Jyväskylä"))
    data = c.get("/api/haku?nimi=x&kaupunki=jyväskylä").get_json()
    assert data["location"]["name"] == "jyväskylä, kaikki apteekit"
    assert [p["name"] for p in data["results"][0]["pharmacies"]] == ["A", "B"]


def test_pharmacy_filter_shows_that_pharmacy_for_every_package(monkeypatch):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R"), Package("X 20 mg 30 fol (Y)", "000002", "R")]
    c = _setup(monkeypatch, packages, {
        "000001": [_jkl("A", "Kyllä"), _jkl("B", "Ei")],
        "000002": [_jkl("A", "Ei"), _jkl("B", "Kyllä")],
    })
    monkeypatch.setattr(laakehaku, "geocode", lambda s, place: (62.24, 25.75, "Jyväskylä"))
    data = c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&apteekki=B").get_json()
    assert [(r["package"]["vnr"], r["pharmacies"][0]["stock"]) for r in data["results"]] == [("000001", "Ei"), ("000002", "Kyllä")]
    assert data["not_in_stock"] == []
    assert data["query"]["kaikki"] is True


def test_unknown_city_or_pharmacy_is_404(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [_jkl("A", "Kyllä")]})
    monkeypatch.setattr(laakehaku, "geocode", lambda s, place: (62.24, 25.75, "x"))
    r = c.get("/api/haku?nimi=x&kaupunki=Atlantis")
    assert r.status_code == 404 and "Atlantis" in r.get_json()["error"]
    r = c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&apteekki=Olematon")
    assert r.status_code == 404 and "Olematon" in r.get_json()["error"]
    assert c.get("/api/haku?nimi=x&apteekki=A").status_code == 400


def test_directory_lists_cities_and_pharmacies(monkeypatch):
    monkeypatch.setattr(laakehaku, "fetch_search_results", lambda s, q: [Package("Burana", "117648", "I")])
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", lambda s, vnr, lat, lng: [_hki("H", "Ei"), _jkl("B", "Ei"), _jkl("A", "Ei")])
    web._clear_caches()
    data = web.app.test_client().get("/api/apteekit").get_json()
    assert data["cities"] == ["Helsinki", "Jyväskylä"]
    assert [(p["city"], p["name"]) for p in data["pharmacies"]] == [("Helsinki", "H"), ("Jyväskylä", "A"), ("Jyväskylä", "B")]


def test_changing_pharmacy_reuses_fetched_stock(monkeypatch):
    n = {"calls": 0}

    def fake_fetch(s, vnr, lat, lng):
        n["calls"] += 1
        return [_jkl("A", "Kyllä"), _jkl("B", "Ei")]

    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {})
    monkeypatch.setattr(laakehaku, "fetch_pharmacies", fake_fetch)
    monkeypatch.setattr(laakehaku, "geocode", lambda s, place: (62.24, 25.75, "Jyväskylä"))
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä").status_code == 200
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&apteekki=B").status_code == 200
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&kaikki=1").status_code == 200
    assert n["calls"] == 1
