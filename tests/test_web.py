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


def test_interchangeables_are_opt_in(monkeypatch):
    packages = [Package("X 10 mg 30 fol (Y)", "000001", "R")]
    alt = Package("Z 10 mg 30 fol (W)", "000009", "R")
    c = _setup(monkeypatch, packages, {"000001": [ph("A", "Kyllä")], "000009": [ph("B", "Kyllä")]})
    monkeypatch.setattr(laakehaku, "fetch_interchangeables", lambda s, vnr: [alt] if vnr == "000001" else [])

    data = c.get("/api/haku?nimi=x").get_json()
    assert data["query"]["rinnakkaiset"] is False
    assert [r["package"]["vnr"] for r in data["results"]] == ["000001"]

    data = c.get("/api/haku?nimi=x&rinnakkaiset=1").get_json()
    assert data["query"]["rinnakkaiset"] is True
    assert sorted(r["package"]["vnr"] for r in data["results"]) == ["000001", "000009"]


def test_index_has_interchangeables_toggle_off_by_default():
    html = web.app.test_client().get("/").get_data(as_text=True)
    assert '<input type="checkbox" name="rinnakkaiset">' in html
    assert 'aria-label="Käytä sijaintiani"' in html and 'aria-label="Tarkenna hakua"' in html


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


def test_only_directory_cities_are_geocoded(monkeypatch):
    calls = []

    def fake_geocode(s, place):
        calls.append(place)
        return 62.24, 25.75, "Jyväskylä"

    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [_jkl("A", "Kyllä")]})
    monkeypatch.setattr(laakehaku, "geocode", fake_geocode)
    # Vapaa teksti ei päädy paikannukseen: tuntematon kaupunki hylätään luettelon perusteella.
    assert c.get("/api/haku?nimi=x&kaupunki=1600 Pennsylvania Avenue").status_code == 404
    # Vanha vapaan paikan parametri ei tee enää mitään.
    assert c.get("/api/haku?nimi=x&paikka=Helsinki").get_json()["location"]["name"] == "Jyväskylän keskusta"
    assert calls == []
    # Luettelon kaupunki paikannetaan luettelon kirjoitusasulla ja vain kerran.
    assert c.get("/api/haku?nimi=x&kaupunki=jyväskylä").status_code == 200
    assert c.get("/api/haku?nimi=y&kaupunki=JYVÄSKYLÄ").status_code == 200
    assert calls == ["Jyväskylä"]


def test_country_limit_applies_only_when_cloudflare_tells_the_country(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    assert c.get("/api/haku?nimi=x", headers={"CF-IPCountry": "FI"}).status_code == 200
    r = c.get("/api/haku?nimi=x", headers={"CF-IPCountry": "US"})
    assert r.status_code == 403 and "Suomesta" in r.get_json()["error"]
    assert c.get("/api/apteekit", headers={"CF-IPCountry": "US"}).status_code == 403
    assert c.get("/api/haku?nimi=x").status_code == 200  # lähiverkko: ei otsaketta
    assert c.get("/", headers={"CF-IPCountry": "US"}).status_code == 200


def test_obvious_bots_are_blocked_from_api(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    for agent in ("curl/8.5.0", "python-requests/2.32", "Mozilla/5.0 (compatible; Googlebot/2.1)", ""):
        assert c.get("/api/haku?nimi=x", headers={"User-Agent": agent}).status_code == 403
    browser = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
    assert c.get("/api/haku?nimi=x", headers={"User-Agent": browser}).status_code == 200


def test_robots_txt_keeps_crawlers_out_of_searches():
    r = web.app.test_client().get("/robots.txt")
    assert r.status_code == 200 and r.mimetype == "text/plain"
    assert "Disallow: /api/" in r.get_data(as_text=True)


def test_hourly_upstream_budget_stops_new_searches(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    monkeypatch.setattr(web._upstream_budget, "per_hour", 2)
    assert c.get("/api/haku?nimi=x").status_code == 200  # kaksi pyyntöä: pakkaukset ja apteekit
    assert c.get("/api/haku?nimi=x").status_code == 200  # välimuistista, ei kuluta budjettia
    r = c.get("/api/haku?nimi=y")
    assert r.status_code == 503 and "paljon hakuja" in r.get_json()["error"]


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
    web._directory()  # kaupungin tarkistus hakee apteekkiluettelon kerran vuorokaudessa
    n["calls"] = 0
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä").status_code == 200
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&apteekki=B").status_code == 200
    assert c.get("/api/haku?nimi=x&kaupunki=Jyväskylä&kaikki=1").status_code == 200
    assert n["calls"] == 1


def _suggest_setup(monkeypatch, names):
    """Ehdotusreitin testiasiakas: lähdepalvelun kutsu korvataan ja kutsut kirjataan."""
    calls = []

    def fake_suggestions(session, prefix, count):
        calls.append((prefix, count))
        if isinstance(names, Exception):
            raise names
        return list(names)

    monkeypatch.setattr(laakehaku, "fetch_suggestions", fake_suggestions)
    web._clear_caches()
    return web.app.test_client(), calls


def test_suggestions_return_names_and_are_cached_case_insensitively(monkeypatch):
    c, calls = _suggest_setup(monkeypatch, ["BURANA", "BURANA-C", "BURANAGEL"])
    r = c.get("/api/ehdotukset?nimi=bur")
    assert r.status_code == 200
    assert r.get_json() == {"ehdotukset": ["BURANA", "BURANA-C", "BURANAGEL"], "kaikki": True}
    assert "max-age=3600" in r.headers["Cache-Control"]
    assert c.get("/api/ehdotukset?nimi=BUR").get_json()["ehdotukset"][0] == "BURANA"
    assert c.get("/api/ehdotukset?nimi=%20Bur%20").status_code == 200
    # Yksi kutsu lähdepalveluun; pyydetään yksi yli enimmäismäärän.
    assert calls == [("bur", web.SUGGEST_MAX + 1)]


def test_suggestions_need_two_to_fifty_characters(monkeypatch):
    c, calls = _suggest_setup(monkeypatch, ["BURANA"])
    for q in ("", "b", " b ", "x" * (web.SUGGEST_MAX_CHARS + 1)):
        r = c.get("/api/ehdotukset", query_string={"nimi": q})
        assert r.status_code == 200 and r.get_json() == {"ehdotukset": [], "kaikki": False}
    assert calls == []


def test_suggestions_are_cut_to_max_count_and_marked_incomplete(monkeypatch):
    c, _ = _suggest_setup(monkeypatch, [f"PARA {i}" for i in range(web.SUGGEST_MAX + 1)])
    data = c.get("/api/ehdotukset?nimi=para").get_json()
    assert len(data["ehdotukset"]) == web.SUGGEST_MAX
    assert data["kaikki"] is False


def test_empty_suggestions_are_complete_and_cached(monkeypatch):
    c, calls = _suggest_setup(monkeypatch, [])
    assert c.get("/api/ehdotukset?nimi=urana").get_json() == {"ehdotukset": [], "kaikki": True}
    c.get("/api/ehdotukset?nimi=urana")
    assert len(calls) == 1


def test_suggestion_rate_limit_is_separate_from_search_limit(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    monkeypatch.setattr(laakehaku, "fetch_suggestions", lambda s, prefix, count: ["XYLITOL"])
    monkeypatch.setattr(web._suggest_limiter, "per_minute", 2)
    monkeypatch.setattr(web._rate_limiter, "per_minute", 1)
    assert c.get("/api/ehdotukset?nimi=xy").status_code == 200
    assert c.get("/api/ehdotukset?nimi=xyl").status_code == 200
    assert c.get("/api/ehdotukset?nimi=xyli").status_code == 429
    # Kirjoittaminen ei kuluttanut hakujen kiintiötä, eikä haku ehdotusten.
    assert c.get("/api/haku?nimi=x").status_code == 200
    assert c.get("/api/haku?nimi=y").status_code == 429


def test_suggestion_budget_is_separate_from_search_budget(monkeypatch):
    c = _setup(monkeypatch, [Package("X 10 mg 30 fol (Y)", "000001", "R")], {"000001": [ph("A", "Kyllä")]})
    monkeypatch.setattr(laakehaku, "fetch_suggestions", lambda s, prefix, count: ["XYLITOL"])
    monkeypatch.setattr(web._suggest_budget, "per_hour", 1)
    assert c.get("/api/ehdotukset?nimi=xy").get_json()["ehdotukset"] == ["XYLITOL"]
    assert c.get("/api/ehdotukset?nimi=xy").get_json()["ehdotukset"] == ["XYLITOL"]  # välimuistista
    r = c.get("/api/ehdotukset?nimi=xyl")
    assert r.status_code == 200 and r.get_json()["ehdotukset"] == []
    assert r.headers["Cache-Control"] == "no-store"
    # Ehdotukset eivät syö hakujen tuntibudjettia.
    assert len(web._upstream_budget._sent) == 0
    assert c.get("/api/haku?nimi=x").status_code == 200


def test_suggestion_failure_gives_empty_list_and_is_not_cached(monkeypatch):
    c, calls = _suggest_setup(monkeypatch, RuntimeError("lähdepalvelu ei vastaa"))
    r = c.get("/api/ehdotukset?nimi=bur")
    assert r.status_code == 200 and r.get_json() == {"ehdotukset": [], "kaikki": False}
    assert r.headers["Cache-Control"] == "no-store"
    c.get("/api/ehdotukset?nimi=bur")
    assert len(calls) == 2  # virhettä ei tallennettu: seuraava pyyntö yrittää uudelleen


def test_suggestions_are_behind_country_and_bot_guards(monkeypatch):
    c, calls = _suggest_setup(monkeypatch, ["BURANA"])
    assert c.get("/api/ehdotukset?nimi=bur", headers={"CF-IPCountry": "US"}).status_code == 403
    assert c.get("/api/ehdotukset?nimi=bur", headers={"User-Agent": "curl/8.5.0"}).status_code == 403
    assert calls == []
