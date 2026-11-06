from pathlib import Path

import pytest

from laakehaku import (
    package_matches,
    parse_distance_km,
    parse_interchangeables,
    parse_pharmacies,
    parse_search_results,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# --- hakutulokset -----------------------------------------------------------


def test_search_results_lists_every_package():
    packages = parse_search_results(load("tulokset.html"))
    assert len(packages) == 30


def test_search_result_has_name_vnr_and_prescription_class():
    first = parse_search_results(load("tulokset.html"))[0]
    assert first.name == "BURANA purukapseli, pehmeä 100 mg 30 fol (ORION PHARMA)"
    assert first.vnr == "576597"
    assert first.prescription == "Itsehoitolääke"


# --- pakkauksen suodatus ----------------------------------------------------


@pytest.mark.parametrize(
    "name, mg, size, expected",
    [
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 fol (ORION PHARMA)", "400", "30", True),
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 kpl (ORION PHARMA)", "400", "30", True),
        ("BURANA tabletti, kalvopäällysteinen 400 mg 100 kpl (ORION PHARMA)", "400", "30", False),
        ("BURANA tabletti, kalvopäällysteinen 800 mg 30 fol (ORION PHARMA)", "400", "30", False),
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 fol (ORION PHARMA)", "400", None, True),
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 fol (ORION PHARMA)", None, "30", True),
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 fol (ORION PHARMA)", None, None, True),
        # "4" ei saa osua "400 mg":hen eikä "30" "300 mg":hen
        ("BURANA tabletti, kalvopäällysteinen 400 mg 30 fol (ORION PHARMA)", "4", None, False),
        ("PANADOL tabletti 300 mg 20 fol (X)", None, "30", False),
        # pilkkuvahvuus
        ("OZEMPIC injektioneste, liuos, esitäytetty kynä 0,25 mg 4x0,25 mg annos (NOVO NORDISK)", "0,25", None, True),
        ("OZEMPIC injektioneste, liuos, esitäytetty kynä 0,25 mg 4x0,25 mg annos (NOVO NORDISK)", "0.25", None, True),
    ],
)
def test_package_matches(name, mg, size, expected):
    assert package_matches(name, mg, size) is expected


# --- vaihtokelpoiset --------------------------------------------------------


def test_interchangeables_include_other_brands_same_size():
    alts = parse_interchangeables(load("tiedot.html"))
    vnrs = [p.vnr for p in alts]
    assert vnrs[0] == "117648"
    assert "070009" in vnrs  # Burana 30 kpl
    assert "145297" in vnrs  # Burana-Caps
    assert "518386" in vnrs  # Ibulinecaps
    names = {p.vnr: p.name for p in alts}
    assert names["518386"].startswith("IBULINECAPS kapseli, pehmeä 400 mg 30 fol")


# --- apteekkilista ----------------------------------------------------------


def test_pharmacies_lists_whole_country():
    pharmacies = parse_pharmacies(load("saat_lahin.html"))
    assert len(pharmacies) == 791


def test_nearest_pharmacy_fields():
    first = parse_pharmacies(load("saat_lahin.html"))[0]
    assert first.name == "Jyväskylän II Uusi apteekki"
    assert first.stock == "Kyllä"
    assert first.distance_km == pytest.approx(0.063)
    assert first.address == "Asemakatu 8, Sokos-keskus, 40100 JYVÄSKYLÄ"
    assert first.open_now is True
    assert first.hours_today == "09:00 - 20:00"
    assert first.phone == "010 501 2000"


def test_closed_pharmacy_is_not_open_now():
    second = parse_pharmacies(load("saat_lahin.html"))[1]
    assert second.name == "Voionmaan sivuapteekki"
    assert second.open_now is False
    assert second.distance_km == pytest.approx(1.0)


def test_stock_states_ei_and_ei_tietoa():
    pharmacies = parse_pharmacies(load("saat_oz.html"))
    states = {p.stock for p in pharmacies}
    assert states == {"Ei", "Ei tietoa"}
    assert sum(p.stock == "Ei tietoa" for p in pharmacies) == 3


@pytest.mark.parametrize(
    "text, km",
    [
        ("› 63 metriä", 0.063),
        ("› 1,0 km", 1.0),
        ("› 12,7 km", 12.7),
        ("› 345 km", 345.0),
    ],
)
def test_parse_distance_km(text, km):
    assert parse_distance_km(text) == pytest.approx(km)


def test_closing_soon_pharmacy_counts_as_open():
    pharmacies = parse_pharmacies(load("saat_lahin.html"))
    kuokkala = next(p for p in pharmacies if p.name == "Kuokkalan apteekki")
    assert kuokkala.open_now is True
    assert kuokkala.open_status == "Sulkeutuu pian"
    first = pharmacies[0]
    assert first.open_status == "Avoinna nyt"
    assert pharmacies[1].open_status == "Suljettu"
