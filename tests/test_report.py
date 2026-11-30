from pathlib import Path

from laakehaku import Package, Pharmacy, format_report, nearby

FIXTURES = Path(__file__).parent / "fixtures"


def ph(name, stock, km, open_now=True):
    return Pharmacy(
        name=name,
        stock=stock,
        distance_km=km,
        address="Katu 1, 40100 JYVÄSKYLÄ",
        open_now=open_now,
        open_status="Avoinna nyt" if open_now else "Suljettu",
        hours_today="09:00 - 18:00",
        phone="010 123 4567",
    )


def test_nearby_filters_by_radius_and_puts_in_stock_first():
    pharmacies = [
        ph("Lähin, ei ole", "Ei", 0.1),
        ph("Toinen, on", "Kyllä", 2.0),
        ph("Kolmas, ei tietoa", "Ei tietoa", 3.0),
        ph("Neljäs, on", "Kyllä", 1.0),
        ph("Kaukana, on", "Kyllä", 40.0),
    ]
    result = nearby(pharmacies, radius_km=15)
    assert [p.name for p in result] == [
        "Neljäs, on",
        "Toinen, on",
        "Lähin, ei ole",
        "Kolmas, ei tietoa",
    ]


def test_report_shows_package_and_one_row_per_pharmacy():
    pkg = Package("BURANA tabletti 400 mg 30 fol (ORION PHARMA)", "117648", "Itsehoitolääke")
    text = format_report(
        pkg,
        [ph("Kuokkalan apteekki", "Kyllä", 2.0), ph("Voionmaan sivuapteekki", "Ei", 1.0, open_now=False)],
    )
    lines = text.splitlines()
    assert "BURANA tabletti 400 mg 30 fol (ORION PHARMA)" in lines[0]
    assert "117648" in lines[0]
    rows = [l for l in lines if "apteekki" in l.lower() and "Vnr" not in l]
    assert len(rows) == 2
    assert rows[0].startswith("Kyllä")
    assert "2,0 km" in rows[0]
    assert "auki" in rows[0]
    assert "010 123 4567" in rows[0]
    assert rows[1].startswith("Ei ")
    assert "suljettu" in rows[1]


def test_report_says_so_when_nothing_in_range():
    pkg = Package("X 1 mg 1 kpl (Y)", "000000", "Reseptilääke")
    text = format_report(pkg, [])
    assert "Ei apteekkeja" in text


def test_city_of_reads_postal_locality():
    from laakehaku import city_of, in_city

    assert city_of(ph("A", "Kyllä", 1.0)) == "Jyväskylä"
    assert city_of(Pharmacy("X", "Ei", 1.0, "Asemakatu 8, Sokos-keskus, 40100 JYVÄSKYLÄ", False, "", "", "")) == "Jyväskylä"
    hki = Pharmacy("H", "Kyllä", 270.0, "Katu 2, 00100 HELSINKI", False, "", "", "")
    rows = [ph("Kaukana, on", "Kyllä", 40.0), hki, ph("Lähin, ei", "Ei", 0.1), ph("Toinen, on", "Kyllä", 2.0)]
    assert [p.name for p in in_city(rows, "jyväskylä")] == ["Toinen, on", "Kaukana, on", "Lähin, ei"]
    assert [p.name for p in in_city(rows, "Jyväskylä", "lähin, ei")] == ["Lähin, ei"]
    assert in_city(rows, "Helsinki") == [hki]
