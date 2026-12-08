"""Lääkehaku: näyttää, missä apteekeissa lääke on juuri nyt varastossa.

Tieto haetaan Apteekkariliiton lääkehakupalvelusta
(laakehakupalvelu.apteekkariliitto.fi), samasta jota apteekki.fi käyttää.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

BASE = "https://laakehakupalvelu.apteekkariliitto.fi"
USER_AGENT = "laakehaku/1.1 (+https://laakehaku.ajdev.fi)"

# Jyväskylän keskusta
DEFAULT_LAT = 62.2426
DEFAULT_LNG = 25.7473
DEFAULT_RADIUS_KM = 15.0


@dataclass(frozen=True)
class Package:
    name: str
    vnr: str
    prescription: str


@dataclass(frozen=True)
class Pharmacy:
    name: str
    stock: str  # "Kyllä" | "Ei" | "Ei tietoa"
    distance_km: float
    address: str
    open_now: bool
    open_status: str  # "Avoinna nyt" | "Sulkeutuu pian" | "Suljettu"
    hours_today: str
    phone: str


# --------------------------------------------------------------------------
# Jäsentimet
# --------------------------------------------------------------------------


try:  # lxml on noin kymmenen kertaa html.parseria nopeampi; ei pakollinen.
    import lxml  # noqa: F401

    _PARSER = "lxml"
except ImportError:  # pragma: no cover
    _PARSER = "html.parser"


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, _PARSER)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _packages_from_listview(soup: BeautifulSoup, prefix: str) -> list[Package]:
    """Lukee ASP.NET-listanäkymän (lv*_lblValmiste_N, lv*_lblDVnr_N, ...)."""
    packages: list[Package] = []
    for i in range(10_000):
        name_el = soup.find(id=f"{prefix}_lblValmiste_{i}")
        if name_el is None:
            break
        vnr_el = soup.find(id=f"{prefix}_lblDVnr_{i}")
        rx_el = soup.find(id=f"{prefix}_lblReseptiluokitus_{i}")
        name = _clean(name_el.get_text())
        # LaakkeenTiedot.aspx:ssa valmistaja on span-elementin ulkopuolella.
        parent_text = _clean(name_el.parent.get_text())
        if parent_text.startswith(name) and len(parent_text) > len(name):
            name = parent_text
        packages.append(
            Package(
                name=name,
                vnr=_clean(vnr_el.get_text()) if vnr_el else "",
                prescription=_clean(rx_el.get_text()) if rx_el else "",
            )
        )
    return packages


def parse_search_results(html: str) -> list[Package]:
    """Laakehakutulokset.aspx -> kaikki hakuehtoon osuvat pakkaukset."""
    return _packages_from_listview(_soup(html), "lvValmisteet")


def parse_interchangeables(html: str) -> list[Package]:
    """LaakkeenTiedot.aspx -> vaihtokelpoiset valmisteet, sama pakkauskoko."""
    return _packages_from_listview(_soup(html), "lvVaihtokelpoiset")


def _number_pattern(value: str) -> str:
    """'0.25' ja '0,25' osuvat molempiin kirjoitustapoihin."""
    return re.escape(value.strip().replace(",", ".")).replace("\\.", "[.,]")


_NUM = r"\d+(?:[.,]\d+)?"
# Vahvuus on luku ja yksikkö: 400 mg, 40 mg/ml, 50 mg/g, 0,5 %, 200 mikrog/annos, 100 U/ml, 2/10 mg/ml.
_STRENGTH_RE = re.compile(
    rf"(?<![\w,./-])({_NUM}(?:/{_NUM})*)\s*"
    r"((?:mg|g|kg|mikrog|µg|mcg|ng|%|U|IU|KY|yks|mmol)(?:/[a-zåäöµ]+)?)(?![\wåäö])",
    re.IGNORECASE,
)
# Pakkauskoko on nimen lopussa ennen myyntiluvan haltijaa: 30 fol, 100 ml, 5 x 3 ml.
_PACK_RE = re.compile(
    rf"(?<![\w,./-])((?:\d+\s*x\s*)?{_NUM})\s*([a-zåäö]+)\s*(?:\([^()]*\))?\s*$",
    re.IGNORECASE,
)
_NEVER_PACK_UNITS = {"mg", "mikrog", "mcg", "ng", "mmol"}


def _pack(name: str):
    m = _PACK_RE.search(name)
    return m if m and m.group(2).lower() not in _NEVER_PACK_UNITS else None


def package_strengths(name: str) -> list[tuple[str, str]]:
    """Nimessä mainitut vahvuudet (luku, yksikkö). Lopun pakkauskokoa (esim. 100 g) ei lasketa."""
    pack = _pack(name)
    body = name[: pack.start()] if pack else name
    return [(m.group(1), m.group(2)) for m in _STRENGTH_RE.finditer(body)]


def package_strength(name: str) -> str | None:
    """Pakkauksen vahvuus näytettävässä muodossa, esim. '400 mg' tai '40 mg/ml'."""
    found = package_strengths(name)
    return f"{found[0][0]} {found[0][1]}" if found else None


def package_size(name: str) -> tuple[str, str] | None:
    """Pakkauskoko: (luku suodatukseen, näytettävä teksti), esim. ('30', '30 fol')."""
    pack = _pack(name)
    if not pack:
        return None
    count = re.sub(r"\s*x\s*", " x ", pack.group(1))
    return re.match(_NUM, count).group(), f"{count} {pack.group(2)}"


def _number_key(text: str) -> float:
    m = re.match(_NUM, text)
    return float(m.group().replace(",", ".")) if m else 0.0


def strength_options(packages: list[Package]) -> list[str]:
    """Pakkausten eri vahvuudet järjestyksessä: ensin yksikön, sitten suuruuden mukaan."""
    found = {s for s in (package_strength(p.name) for p in packages) if s}
    return sorted(found, key=lambda s: (s.split(" ", 1)[1].lower(), _number_key(s)))


def size_options(packages: list[Package]) -> list[tuple[str, str]]:
    """Pakkausten eri koot (luku, teksti) suuruusjärjestyksessä. Sama luku eri yksiköillä näkyy pelkkänä lukuna."""
    labels: dict[str, set[str]] = {}
    for p in packages:
        size = package_size(p.name)
        if size:
            labels.setdefault(size[0], set()).add(size[1])
    return [
        (value, next(iter(texts)) if len(texts) == 1 else value)
        for value, texts in sorted(labels.items(), key=lambda kv: _number_key(kv[0]))
    ]


def package_matches(name: str, mg: str | None, size: str | None) -> bool:
    """Osuuko pakkauksen nimi annettuun vahvuuteen ja pakkauskokoon.

    Vahvuus on pelkkä luku ('400', '0,25') tai luku ja yksikkö ('40 mg/ml', '0,5 %').
    Pelkkä luku osuu mihin tahansa yksikköön.
    """
    if mg:
        m = re.fullmatch(rf"\s*({_NUM}(?:/{_NUM})*)\s*(.*?)\s*", mg)
        if not m:
            return False
        want_num = m.group(1).replace(",", ".")
        want_unit = re.sub(r"\s+", "", m.group(2)).casefold()

        def hit(num: str, unit: str) -> bool:
            num = num.replace(",", ".")
            if want_num != num and want_num not in num.split("/"):
                return False
            return not want_unit or unit.casefold() == want_unit

        if not any(hit(num, unit) for num, unit in package_strengths(name)):
            return False
    if size:
        # Pakkauskoko on luku, jota seuraa yksikkö (fol, kpl, ml, ...) tai
        # 'x' (esim. 4x0,25 mg). Vahvuus '300 mg' ei saa osua kokoon '30'.
        if not re.search(
            rf"(?<![\d,.]){_number_pattern(size)}(?:\s*x|\s+(?!mg\b)[a-zåäö]+)",
            name,
            flags=re.IGNORECASE,
        ):
            return False
    return True


def parse_distance_km(text: str) -> float:
    m = re.search(r"([\d\s]+(?:,\d+)?)\s*(metriä|m|km)\b", text)
    if not m:
        raise ValueError(f"Etäisyyttä ei voitu lukea: {text!r}")
    value = float(m.group(1).replace(" ", "").replace(",", "."))
    return value / 1000 if m.group(2) != "km" else value


def parse_pharmacies(html: str) -> list[Pharmacy]:
    """EtsiApteekkiSaatavuus.aspx -> apteekit etäisyysjärjestyksessä."""
    soup = _soup(html)
    result: list[Pharmacy] = []
    for div in soup.select("div.apteekki"):
        name = _clean(div.select_one(".otsake .nimi").get_text())
        stock = _clean(div.select_one(".otsake .varastossa").get_text())
        distance = parse_distance_km(div.select_one(".etaisyys").get_text())
        address = _clean(div.select_one(".osoite").get_text())

        avoinna = div.select_one("div.avoinna")
        open_now = False
        open_status = ""
        hours_today = ""
        if avoinna is not None:
            label = avoinna.find("span")
            full = _clean(avoinna.get_text())
            if label is not None:
                classes = label.get("class") or []
                open_now = "avoinna" in classes or "sulkeutuu" in classes
                label_text = _clean(label.get_text())
                open_status = label_text.rstrip(":").strip()
                full = _clean(full.replace(label_text, "", 1))
            # "tiistai 09:00 - 20:00" -> "09:00 - 20:00"
            hours_today = re.sub(r"^[a-zåäö]+\s+", "", full)

        phone_el = div.select_one(".puhelin")
        phone = _clean(phone_el.get_text()).removeprefix("Puhelin:").strip() if phone_el else ""

        result.append(
            Pharmacy(
                name=name,
                stock=stock,
                distance_km=distance,
                address=address,
                open_now=open_now,
                open_status=open_status,
                hours_today=hours_today,
                phone=phone,
            )
        )
    return result


# --------------------------------------------------------------------------
# Raportti
# --------------------------------------------------------------------------

_STOCK_ORDER = {"Kyllä": 0, "Ei": 1, "Ei tietoa": 2}


def nearby(pharmacies: list[Pharmacy], radius_km: float) -> list[Pharmacy]:
    """Säteen sisällä olevat apteekit: varastossa olevat ensin, sitten etäisyys."""
    inside = [p for p in pharmacies if p.distance_km <= radius_km]
    return sorted(inside, key=lambda p: (_STOCK_ORDER.get(p.stock, 9), p.distance_km))


_CITY_RE = re.compile(r"\b\d{5}\s+(.+?)\s*$")


def city_of(pharmacy: Pharmacy) -> str:
    """Osoitteen postitoimipaikka: 'Polttolinja 7, 40520 JYVÄSKYLÄ' -> 'Jyväskylä'."""
    m = _CITY_RE.search(pharmacy.address)
    raw = m.group(1) if m else pharmacy.address.rsplit(",", 1)[-1]
    return raw.strip().title()


def in_city(pharmacies: list[Pharmacy], city: str, pharmacy: str | None = None) -> list[Pharmacy]:
    """Kaupungin (postitoimipaikan) apteekit, halutessa vain nimetty apteekki. Varastossa olevat ensin."""
    want = city.strip().casefold()
    chosen = [p for p in pharmacies if city_of(p).casefold() == want]
    if pharmacy:
        want_name = pharmacy.strip().casefold()
        chosen = [p for p in chosen if p.name.casefold() == want_name]
    return sorted(chosen, key=lambda p: (_STOCK_ORDER.get(p.stock, 9), p.distance_km))


def _fmt_km(km: float) -> str:
    if km < 1:
        return f"{round(km * 1000)} m"
    return f"{km:.1f} km".replace(".", ",")


def format_report(package: Package, pharmacies: list[Pharmacy], empty_msg: str = "Ei apteekkeja hakusäteellä.") -> str:
    lines = [f"{package.name}  Vnr {package.vnr}  [{package.prescription}]"]
    if not pharmacies:
        lines.append(f"  {empty_msg}")
        return "\n".join(lines)
    name_w = max(len(p.name) for p in pharmacies)
    for p in pharmacies:
        status = {"Avoinna nyt": "auki", "Sulkeutuu pian": "sulkeutuu"}.get(p.open_status, "suljettu")
        lines.append(
            f"{p.stock:<9} {_fmt_km(p.distance_km):>8}  {p.name:<{name_w}}  "
            f"{status:<9} {p.hours_today:<15} {p.phone}  {p.address}"
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Verkko
# --------------------------------------------------------------------------


def _session():
    import requests

    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def fetch_search_results(session, query: str) -> list[Package]:
    r = session.get(f"{BASE}/Laakehakutulokset.aspx", params={"ehto": query}, timeout=30)
    r.raise_for_status()
    return parse_search_results(r.text)


def fetch_interchangeables(session, vnr: str) -> list[Package]:
    r = session.get(f"{BASE}/LaakkeenTiedot.aspx", params={"DVnr": vnr}, timeout=30)
    r.raise_for_status()
    return parse_interchangeables(r.text)


def fetch_suggestions(session, prefix: str, count: int = 10) -> list[str]:
    """Kauppanimet, jotka alkavat annetulla tekstillä (lähdepalvelun oma täydennysrajapinta)."""
    r = session.post(
        f"{BASE}/Taydenna.asmx/Laakelista",
        data=json.dumps({"prefixText": prefix, "count": count}),
        headers={"Content-Type": "application/json; charset=utf-8"},
        timeout=5,  # myöhässä tuleva ehdotus on hyödytön
    )
    r.raise_for_status()
    return [str(name) for name in (r.json().get("d") or [])]


class PlaceNotFound(Exception):
    pass


NOMINATIM = "https://nominatim.openstreetmap.org/search"


def geocode(session, place: str) -> tuple[float, float, str]:
    """Paikan nimi tai osoite -> (lat, lng, selkonimi). Käyttää OpenStreetMapin Nominatimia."""
    r = session.get(
        NOMINATIM,
        params={"q": place, "format": "jsonv2", "countrycodes": "fi", "limit": 1},
        timeout=30,
    )
    r.raise_for_status()
    hits = r.json()
    if not hits:
        raise PlaceNotFound(place)
    hit = hits[0]
    # "Vaajakoski, Vaajakoski-Jyskä, Jyväskylä, Jyväskylän seutukunta, ..." -> kolme ensimmäistä osaa
    name = ", ".join(part.strip() for part in hit.get("display_name", place).split(",")[:3])
    return float(hit["lat"]), float(hit["lon"]), name


def fetch_pharmacies(session, vnr: str, lat: float, lng: float) -> list[Pharmacy]:
    r = session.get(
        f"{BASE}/EtsiApteekkiSaatavuus.aspx",
        params={"DVnr": vnr, "lat": lat, "lng": lng, "Vk": 0, "Ka": 1},
        timeout=60,
    )
    r.raise_for_status()
    return parse_pharmacies(r.text)


# --------------------------------------------------------------------------
# Haku (yhteinen komentoriville ja web-käyttöliittymälle)
# --------------------------------------------------------------------------

MANY_PACKAGES = 8  # tätä useammasta pakkauksesta kerrotaan, että haku kestää


class SearchError(Exception):
    """Haku ei tuottanut tulosta syystä, joka kerrotaan käyttäjälle sellaisenaan."""

    def __init__(self, message: str, packages: list[Package] | None = None, kind: str | None = None):
        super().__init__(message)
        self.message = message
        self.packages = packages or []
        # "too_many" tai "no_match": käyttöliittymä voi tarjota vahvuudet ja koot valittaviksi.
        self.kind = kind


@dataclass(frozen=True)
class PackageResult:
    package: Package
    pharmacies: list[Pharmacy]  # hakusäteellä, varastossa olevat ensin


@dataclass(frozen=True)
class SearchResult:
    lat: float
    lng: float
    radius_km: float
    results: list[PackageResult]  # pakkaukset, joille löytyi näytettäviä apteekkeja
    not_in_stock: list[Package]  # pakkaukset, joita ei ole missään säteellä (vain kun show_all=False)
    package_count: int  # haettujen pakkausten määrä yhteensä


def search(
    session,
    name: str,
    mg: str | None,
    size: str | None,
    lat: float,
    lng: float,
    radius_km: float = DEFAULT_RADIUS_KM,
    *,
    interchangeables: bool = True,
    show_all: bool = False,
    max_packages: int | None = None,
    city: str | None = None,
    pharmacy: str | None = None,
    progress=None,
    fetchers=None,
) -> SearchResult:
    """Hakee lääkkeen pakkaukset ja niiden saatavuuden lähiapteekeista.

    Jos city on annettu, hakusäteen sijaan otetaan mukaan kaupungin (postitoimipaikan)
    apteekit, ja pharmacy rajaa niistä yhden nimen perusteella. Kun yksi apteekki on
    valittu, näytetään sen tilanne joka pakkaukselle (show_all).
    progress(viesti) kutsutaan, kun haku on pitkä. Nostaa SearchErrorin, jos tuotteita
    ei löydy, mikään ei täsmää vahvuuteen/kokoon tai pakkauksia on yli max_packages.
    fetchers on valinnainen (search_results, interchangeables, pharmacies) -kolmikko,
    jolla kutsuja voi esimerkiksi välimuistittaa palvelupyynnöt.
    """
    if pharmacy:
        show_all = True
    if fetchers is None:
        fetchers = (fetch_search_results, fetch_interchangeables, fetch_pharmacies)
    get_results, get_interchangeables, get_pharmacies = fetchers
    from concurrent.futures import ThreadPoolExecutor

    found = get_results(session, name)
    if not found:
        raise SearchError(f"Hakuehdolla '{name}' ei löytynyt tuotteita.")
    matching = [p for p in found if package_matches(p.name, mg, size)]
    if not matching:
        raise SearchError(
            f"Hakuehdolla '{name}' löytyi {len(found)} pakkausta, mutta mikään ei täsmää vahvuuteen/kokoon.",
            packages=found,
            kind="no_match",
        )

    # Laajenna rinnakkaisvalmisteisiin (sama pakkauskoko), poista kaksoiskappaleet.
    packages: dict[str, Package] = {p.vnr: p for p in matching}
    if interchangeables:
        with ThreadPoolExecutor(max_workers=4) as pool:
            alt_lists = list(pool.map(lambda p: get_interchangeables(session, p.vnr), matching))
        for alts in alt_lists:
            for alt in alts:
                packages.setdefault(alt.vnr, alt)

    pkgs = list(packages.values())
    if max_packages is not None and len(pkgs) > max_packages:
        raise SearchError(
            f"Hakuun osuu {len(pkgs)} pakkausta (enintään {max_packages}). "
            "Tarkenna hakua antamalla vahvuus ja pakkauskoko.",
            packages=pkgs,
            kind="too_many",
        )
    if progress is not None and len(pkgs) > MANY_PACKAGES:
        progress(f"Haetaan {len(pkgs)} pakkauksen saatavuus, tämä kestää hetken...")
    with ThreadPoolExecutor(max_workers=4) as pool:
        all_lists = list(pool.map(lambda pkg: get_pharmacies(session, pkg.vnr, lat, lng), pkgs))

    if city and all_lists and not in_city(all_lists[0], city):
        raise SearchError(f"Kaupungista '{city}' ei löytynyt yhtään apteekkia.")
    if pharmacy and all_lists and city and not in_city(all_lists[0], city, pharmacy):
        raise SearchError(f"Apteekkia '{pharmacy}' ei löytynyt kaupungista '{city}'.")

    results: list[PackageResult] = []
    not_in_stock: list[Package] = []
    for pkg, all_pharmacies in zip(pkgs, all_lists):
        pharmacies = in_city(all_pharmacies, city, pharmacy) if city else nearby(all_pharmacies, radius_km)
        if not show_all:
            pharmacies = [p for p in pharmacies if p.stock == "Kyllä"]
            if not pharmacies:
                not_in_stock.append(pkg)
                continue
        results.append(PackageResult(pkg, pharmacies))
    return SearchResult(lat, lng, radius_km, results, not_in_stock, len(pkgs))


# --------------------------------------------------------------------------
# Komentorivi
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(
        prog="laake",
        description="Näyttää, missä apteekeissa lääke on juuri nyt varastossa.",
        epilog="Esim: laake burana 400 30      laake ozempic 1 --km 50      laake burana 400 -p helsinki",
    )
    ap.add_argument("nimi", help="lääkkeen nimi (tai alku)")
    ap.add_argument("mg", nargs="?", help="vahvuus, esim. 400, 0,25 tai '40 mg/ml'")
    ap.add_argument("koko", nargs="?", help="pakkauskoko, esim. 30")
    ap.add_argument("-p", "--paikka", help="paikan nimi tai osoite, esim. 'Palokka' tai 'Kauppakatu 1, Jyväskylä' (oletus Jyväskylän keskusta)")
    ap.add_argument("--lat", type=float, help="leveysaste (vaihtoehto --paikka:lle)")
    ap.add_argument("--lng", type=float, help="pituusaste (vaihtoehto --paikka:lle)")
    ap.add_argument("--km", type=float, default=DEFAULT_RADIUS_KM, help=f"hakusäde km (oletus {DEFAULT_RADIUS_KM:g})")
    ap.add_argument("--kaupunki", help="näytä kaupungin (postitoimipaikan) kaikki apteekit säteen sijaan, esim. 'Jyväskylä'")
    ap.add_argument("--apteekki", help="vain tämä apteekki (nimi täsmälleen), vaatii --kaupunki")
    ap.add_argument("--ei-rinnakkaisia", action="store_true", help="älä hae vaihtokelpoisia rinnakkaisvalmisteita")
    ap.add_argument("--kaikki", action="store_true", help="näytä myös apteekit ja pakkaukset, joissa tuotetta EI ole varastossa")
    args = ap.parse_args(argv)
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if not sys.stderr.isatty():
        sys.stderr.reconfigure(encoding="utf-8")

    s = _session()

    if args.apteekki and not args.kaupunki:
        print("--apteekki vaatii --kaupunki.", file=sys.stderr)
        return 1
    if args.kaupunki and not args.paikka and args.lat is None:
        args.paikka = args.kaupunki  # etäisyydet kaupungin keskustasta

    if args.paikka:
        try:
            lat, lng, place_name = geocode(s, args.paikka)
        except PlaceNotFound:
            print(f"Paikkaa '{args.paikka}' ei löytynyt.", file=sys.stderr)
            return 1
        print(f"Sijainti: {place_name} ({lat:.4f}, {lng:.4f})", file=sys.stderr)
    elif args.lat is not None or args.lng is not None:
        if args.lat is None or args.lng is None:
            print("Anna sekä --lat että --lng.", file=sys.stderr)
            return 1
        lat, lng = args.lat, args.lng
    else:
        lat, lng = DEFAULT_LAT, DEFAULT_LNG

    try:
        result = search(
            s, args.nimi, args.mg, args.koko, lat, lng, args.km,
            interchangeables=not args.ei_rinnakkaisia,
            show_all=args.kaikki,
            city=args.kaupunki,
            pharmacy=args.apteekki,
            progress=lambda msg: print(msg, file=sys.stderr),
        )
    except SearchError as e:
        print(e.message, file=sys.stderr)
        if e.packages:
            print("Pakkaukset:", file=sys.stderr)
            for p in e.packages:
                print(f"  {p.name}", file=sys.stderr)
        return 1

    for i, r in enumerate(result.results):
        if i:
            print()
        print(format_report(r.package, r.pharmacies))

    if result.not_in_stock:
        if result.results:
            print()
        n = len(result.not_in_stock)
        where = f"kaupungissa {args.kaupunki}" if args.kaupunki else f"{args.km:g} km säteellä"
        print(f"Ei varastossa yhdessäkään apteekissa {where}: "
              f"{n} pakkaus{'' if n == 1 else 'ta'} (näytä --kaikki):")
        for pkg in result.not_in_stock:
            print(f"  {pkg.name}")
    elif not result.results:
        print(f"Ei apteekkeja {args.km:g} km säteellä.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
