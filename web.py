"""Lääkehaun web-käyttöliittymä (Flask). Käyttää samaa hakulogiikkaa kuin komentorivi.

Reitit:
  GET /              lomake ja tulokset (yksi sivu, tulokset haetaan /api/haku:sta)
  GET /api/haku      JSON-haku: nimi, mg, koko, kaupunki, apteekki, kaikki, rinnakkaiset
                     (tai säteellä: lat+lng, km)
  GET /api/apteekit  kaikkien apteekkien nimi, kaupunki ja osoite (lomakkeen valintalistat)
  GET /api/ehdotukset  nimen alulla alkavat kauppanimet hakukentän ehdotuslistaan: nimi
  GET /robots.txt    hakurobotit pois hauista
  GET /healthz       elossaolotarkistus

Väärinkäytön ja ylikuorman esto (kaikki /api/-reiteillä):
  - maarajaus Cloudflaren CF-IPCountry-otsakkeesta (LAAKEHAKU_ALLOWED_COUNTRIES, oletus FI)
  - ilmeiset botit estetään User-Agentin perusteella (LAAKEHAKU_BLOCK_BOTS)
  - hakuja enintään LAAKEHAKU_RATE_LIMIT_PER_MIN minuutissa per IP ja LAAKEHAKU_MAX_CONCURRENT yhtä aikaa
  - lähteviä pyyntöjä Apteekkariliiton palveluun enintään LAAKEHAKU_UPSTREAM_PER_HOUR tunnissa
  - ehdotuksilla omat rajansa, jotta kirjoittaminen ei kuluta hakujen kiintiöitä:
    LAAKEHAKU_SUGGEST_PER_MIN minuutissa per IP ja LAAKEHAKU_SUGGEST_UPSTREAM_PER_HOUR lähtevää pyyntöä tunnissa
  - paikannus (Nominatim) vain apteekkiluettelon kaupungeille, enintään yksi pyyntö sekunnissa
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import OrderedDict, deque
from dataclasses import asdict

from flask import Flask, jsonify, render_template, request

import laakehaku
from laakehaku import DEFAULT_LAT, DEFAULT_LNG, DEFAULT_RADIUS_KM, SearchError

MAX_PACKAGES = int(os.environ.get("LAAKEHAKU_MAX_PACKAGES", "40"))
MAX_RADIUS_KM = 200.0
RATE_LIMIT_PER_MIN = int(os.environ.get("LAAKEHAKU_RATE_LIMIT_PER_MIN", "10"))
MAX_CONCURRENT_SEARCHES = int(os.environ.get("LAAKEHAKU_MAX_CONCURRENT", "3"))
UPSTREAM_PER_HOUR = int(os.environ.get("LAAKEHAKU_UPSTREAM_PER_HOUR", "2000"))
# Ehdotukset (hakukentän automaattitäydennys): omat rajat, erillään varsinaisista hauista.
SUGGEST_PER_MIN = int(os.environ.get("LAAKEHAKU_SUGGEST_PER_MIN", "60"))
SUGGEST_UPSTREAM_PER_HOUR = int(os.environ.get("LAAKEHAKU_SUGGEST_UPSTREAM_PER_HOUR", "600"))
SUGGEST_CACHE_SECONDS = 24 * 3600  # kauppanimet muuttuvat harvoin
SUGGEST_MAX = 100  # kahden kirjaimen aluilla nimiä on enimmillään noin sata: käytännössä lista on aina täydellinen
SUGGEST_MIN_CHARS = 2
SUGGEST_MAX_CHARS = 50
# Sallitut maat (ISO-koodit pilkulla eroteltuna). Tyhjä = ei maarajausta.
ALLOWED_COUNTRIES = {
    c.strip().upper() for c in os.environ.get("LAAKEHAKU_ALLOWED_COUNTRIES", "FI").split(",") if c.strip()
}
BLOCK_BOTS = os.environ.get("LAAKEHAKU_BLOCK_BOTS", "1") not in ("0", "false", "")
_BOT_UA = re.compile(
    r"bot\b|crawl|spider|scrapy|python-requests|python-urllib|aiohttp|httpx|curl|wget|go-http-client|okhttp|java/|libwww",
    re.IGNORECASE,
)
GEOCODE_MIN_INTERVAL = 1.0  # Nominatimin käyttöehto: enintään yksi pyyntö sekunnissa
RESULT_CACHE_SECONDS = 90  # valmis vastaus
STOCK_CACHE_SECONDS = 120  # yhden pakkauksen apteekkilista: apteekin vaihto samassa haussa on heti valmis
PACKAGE_CACHE_SECONDS = 3600  # pakkausluettelot muuttuvat harvoin
GEOCODE_CACHE_SIZE = 500
DIRECTORY_CACHE_SECONDS = 24 * 3600
DIRECTORY_QUERY = "burana"  # mikä tahansa tuote: apteekkilista on sama jokaiselle

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False

_session = laakehaku._session()
_search_slots = threading.BoundedSemaphore(MAX_CONCURRENT_SEARCHES)


class _TTLCache:
    """Pieni säieturvallinen välimuisti: (avain -> arvo) vanhenemisajalla ja kokorajalla."""

    def __init__(self, ttl: float | None, maxsize: int):
        self.ttl = ttl
        self.maxsize = maxsize
        self._data: OrderedDict[object, tuple[float, object]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            stamp, value = hit
            if self.ttl is not None and time.monotonic() - stamp > self.ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return value

    def put(self, key, value):
        with self._lock:
            self._data[key] = (time.monotonic(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)


_geocode_cache = _TTLCache(ttl=None, maxsize=GEOCODE_CACHE_SIZE)
_result_cache = _TTLCache(ttl=RESULT_CACHE_SECONDS, maxsize=200)
_directory_cache = _TTLCache(ttl=DIRECTORY_CACHE_SECONDS, maxsize=1)
_directory_lock = threading.Lock()
_search_results_cache = _TTLCache(ttl=PACKAGE_CACHE_SECONDS, maxsize=500)
_interchangeables_cache = _TTLCache(ttl=PACKAGE_CACHE_SECONDS, maxsize=2000)
_stock_cache = _TTLCache(ttl=STOCK_CACHE_SECONDS, maxsize=400)
_suggest_cache = _TTLCache(ttl=SUGGEST_CACHE_SECONDS, maxsize=2000)


def _cached(cache: _TTLCache, key, compute):
    hit = cache.get(key)
    if hit is None:
        hit = compute()
        cache.put(key, hit)
    return hit


class _HourlyBudget:
    """Liukuva tunti: montako pyyntöä lähdepalveluun on lähtenyt, ja onko katto täynnä."""

    def __init__(self, per_hour: int):
        self.per_hour = per_hour
        self._sent: deque[float] = deque()
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        while self._sent and now - self._sent[0] > 3600:
            self._sent.popleft()

    def spend(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            self._sent.append(now)

    def exhausted(self) -> bool:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            return len(self._sent) >= self.per_hour


_upstream_budget = _HourlyBudget(UPSTREAM_PER_HOUR)
_suggest_budget = _HourlyBudget(SUGGEST_UPSTREAM_PER_HOUR)


def _upstream(fetch, *args):
    """Jokainen välimuistin ohi menevä pyyntö Apteekkariliiton palveluun kuluttaa tuntibudjettia."""
    _upstream_budget.spend()
    return fetch(_session, *args)


def _get_search_results(session, query):
    return _cached(_search_results_cache, query.casefold(), lambda: _upstream(laakehaku.fetch_search_results, query))


def _get_interchangeables(session, vnr):
    return _cached(_interchangeables_cache, vnr, lambda: _upstream(laakehaku.fetch_interchangeables, vnr))


def _get_pharmacies(session, vnr, lat, lng):
    key = (vnr, round(lat, 4), round(lng, 4))
    return _cached(_stock_cache, key, lambda: _upstream(laakehaku.fetch_pharmacies, vnr, lat, lng))


_FETCHERS = (_get_search_results, _get_interchangeables, _get_pharmacies)


def _clear_caches():
    for c in (_geocode_cache, _result_cache, _directory_cache, _search_results_cache, _interchangeables_cache,
              _stock_cache, _suggest_cache):
        with c._lock:
            c._data.clear()
    _rate_limiter._hits.clear()
    _suggest_limiter._hits.clear()
    _upstream_budget._sent.clear()
    _suggest_budget._sent.clear()
    _geocode_state["last"] = 0.0


def _directory() -> dict:
    """Kaikki apteekit (nimi, kaupunki, osoite) kaupungeittain. Haetaan kerran vuorokaudessa."""
    hit = _directory_cache.get("all")
    if hit is not None:
        return hit
    with _directory_lock:
        hit = _directory_cache.get("all")
        if hit is not None:
            return hit
        found = _get_search_results(_session, DIRECTORY_QUERY)
        if not found:
            raise RuntimeError("apteekkiluetteloa ei saatu: hakusana ei tuottanut pakkauksia")
        pharmacies = _upstream(laakehaku.fetch_pharmacies, found[0].vnr, DEFAULT_LAT, DEFAULT_LNG)
        entries = sorted(
            ({"name": p.name, "city": laakehaku.city_of(p), "address": p.address} for p in pharmacies),
            key=lambda e: (e["city"].casefold(), e["name"].casefold()),
        )
        cities = sorted({e["city"] for e in entries}, key=str.casefold)
        payload = {"cities": cities, "pharmacies": entries}
        _directory_cache.put("all", payload)
        return payload


class _RateLimiter:
    """Kiinteä ikkuna: enintään n hakua minuutissa per asiakas."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < 60]
            if len(hits) >= self.per_minute:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            if len(self._hits) > 10_000:  # älä kasva rajatta
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] > 60]:
                    del self._hits[k]
            return True


_rate_limiter = _RateLimiter(RATE_LIMIT_PER_MIN)
_suggest_limiter = _RateLimiter(SUGGEST_PER_MIN)


def _client_ip() -> str:
    # Liikenne tulee vain Cloudflare Tunnelin kautta, joten tähän otsakkeeseen voi luottaa.
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"


_geocode_lock = threading.Lock()
_geocode_state = {"last": 0.0}


def _geocode(place: str) -> tuple[float, float, str]:
    """Paikantaa kaupungin Nominatimista. Kutsutaan vain apteekkiluettelon kaupungeille, yksi kerrallaan."""
    key = place.strip().casefold()
    hit = _geocode_cache.get(key)
    if hit is not None:
        return hit
    with _geocode_lock:
        hit = _geocode_cache.get(key)
        if hit is None:
            wait = GEOCODE_MIN_INTERVAL - (time.monotonic() - _geocode_state["last"])
            if _geocode_state["last"] and wait > 0:
                time.sleep(wait)
            try:
                hit = laakehaku.geocode(_session, place)
            finally:
                _geocode_state["last"] = time.monotonic()
            _geocode_cache.put(key, hit)
    return hit


def _known_city(city: str) -> tuple[bool, str]:
    """(onko kaupunki apteekkiluettelossa, luettelon kirjoitusasu). Jos luetteloa ei saada, ei tiedetä: (False, '')."""
    try:
        cities = _directory()["cities"]
    except Exception:
        app.logger.warning("directory unavailable, city %r not verified", city)
        return False, ""
    for known in cities:
        if known.casefold() == city.casefold():
            return True, known
    return False, city


def _float(name: str, default: float | None, lo: float | None = None, hi: float | None = None) -> float | None:
    raw = (request.args.get(name) or "").strip().replace(",", ".")
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise _BadRequest(f"Virheellinen arvo kentässä '{name}'.")
    if lo is not None and value < lo or hi is not None and value > hi:
        raise _BadRequest(f"Arvo kentässä '{name}' ei kelpaa.")
    return value


def _flag(name: str, default: bool) -> bool:
    raw = (request.args.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "on", "yes", "kyllä")


class _BadRequest(Exception):
    pass


def _package(p: laakehaku.Package) -> dict:
    return asdict(p)


def _narrow(e: SearchError, name: str, mg: str | None, size: str | None) -> dict | None:
    """Rajausehdotus käyttöliittymälle, kun pakkauksia on liikaa tai mikään ei täsmää.

    Pakkauslistan sijaan käyttäjälle tarjotaan vahvuudet tai pakkauskoot valittaviksi:
    kentta on hakuparametri, johon valittu arvo asetetaan, ja tyhjenna parametrit, jotka poistetaan.
    """
    if e.kind not in ("too_many", "no_match"):
        return None
    n = len(e.packages)
    strengths = laakehaku.strength_options(e.packages)
    sizes = laakehaku.size_options(e.packages)

    def by_strength(title: str, text: str, clear: list[str]) -> dict:
        return {"otsikko": title, "teksti": text, "kentta": "mg", "tyhjenna": clear,
                "vaihtoehdot": [{"arvo": s, "nimi": s} for s in strengths]}

    def by_size(title: str, text: str, clear: list[str]) -> dict:
        return {"otsikko": title, "teksti": text, "kentta": "koko", "tyhjenna": clear,
                "vaihtoehdot": [{"arvo": value, "nimi": label} for value, label in sizes]}

    if e.kind == "no_match":
        if mg and size:
            what = f"vahvuudella {mg} ja pakkauskoolla {size}"
        else:
            what = f"vahvuudella {mg}" if mg else f"pakkauskoolla {size}"
        text = f"Haulla ”{name}” löytyy {n} pakkausta, mutta ei {what}."
        if strengths:
            return by_strength("Tätä vahvuutta tai kokoa ei löytynyt", text + " Valitse vahvuus:", ["koko"])
        if sizes:
            return by_size("Tätä vahvuutta tai kokoa ei löytynyt", text + " Valitse pakkauskoko:", ["mg"])
        return {"otsikko": "Tätä vahvuutta tai kokoa ei löytynyt", "teksti": text + " Kokeile ilman tarkennuksia.",
                "kentta": None, "tyhjenna": [], "vaihtoehdot": []}

    if not mg and len(strengths) > 1:
        return by_strength(
            "Mikä vahvuus?",
            f"Haulla ”{name}” löytyy {n} eri pakkausta. Valitse vahvuus.", [])
    if not size and len(sizes) > 1:
        start = f"Vahvuudella {mg}" if mg else f"Haulla ”{name}”"
        return by_size("Mikä pakkauskoko?", f"{start} löytyy vielä {n} eri pakkausta. Valitse pakkauskoko.", [])
    return {"otsikko": "Tarkenna lääkkeen nimeä",
            "teksti": f"Haulla ”{name}” löytyy {n} eri pakkausta, eikä niin montaa voi hakea kerralla. "
                      "Kirjoita valmisteen nimi tarkemmin.",
            "kentta": None, "tyhjenna": [], "vaihtoehdot": []}


def _pharmacy(p: laakehaku.Pharmacy) -> dict:
    return asdict(p)


@app.get("/")
def index():
    return render_template(
        "index.html",
        default_radius=DEFAULT_RADIUS_KM,
        max_packages=MAX_PACKAGES,
    )


@app.before_request
def _guard_api():
    """Maarajaus ja bottien esto hakurajapinnalle. Sivu itse ja /healthz ovat aina auki."""
    if not request.path.startswith("/api/"):
        return None
    # Cloudflare asettaa CF-IPCountryn itse eikä päästä asiakkaan omaa arvoa läpi. Ilman Cloudflarea
    # (lähiverkkokokeilu) otsaketta ei ole, eikä rajausta silloin tehdä.
    country = (request.headers.get("CF-IPCountry") or "").upper()
    if ALLOWED_COUNTRIES and country and country not in ALLOWED_COUNTRIES:
        return jsonify({"error": "Lääkehaku toimii vain Suomesta."}), 403
    if BLOCK_BOTS:
        agent = request.headers.get("User-Agent") or ""
        if not agent or _BOT_UA.search(agent):
            return jsonify({"error": "Automaattiset haut on estetty."}), 403
    return None


@app.get("/robots.txt")
def robots():
    # Hakulinkit (?nimi=...) käynnistävät haun, joten robotit pidetään poissa niistä ja rajapinnasta.
    body = "User-agent: *\nDisallow: /api/\nDisallow: /*?\n"
    return body, 200, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "public, max-age=86400"}


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/apteekit")
def api_directory():
    try:
        payload = _directory()
    except Exception:
        app.logger.exception("directory failed")
        return jsonify({"error": "Apteekkiluetteloa ei saatu lääkehakupalvelusta."}), 502
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


def _no_suggestions():
    """Tyhjä ehdotuslista, jota selain ei saa tallentaa: ehdotusten puuttuminen ei ole käyttäjälle virhe."""
    resp = jsonify({"ehdotukset": [], "kaikki": False})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/ehdotukset")
def api_suggest():
    """Hakukentän ehdotukset: kauppanimet, jotka alkavat kirjoitetulla tekstillä.

    kaikki = lista on täydellinen, jolloin selain voi suodattaa pidemmät alut itse ilman uutta pyyntöä.
    """
    prefix = " ".join((request.args.get("nimi") or "").split())
    if not SUGGEST_MIN_CHARS <= len(prefix) <= SUGGEST_MAX_CHARS:
        return _no_suggestions()
    if not _suggest_limiter.allow(_client_ip()):
        return jsonify({"error": "Liian monta pyyntöä lyhyessä ajassa."}), 429

    key = prefix.casefold()
    payload = _suggest_cache.get(key)
    if payload is None:
        if _suggest_budget.exhausted():
            app.logger.warning("suggestion budget exhausted (%d/h)", SUGGEST_UPSTREAM_PER_HOUR)
            return _no_suggestions()
        _suggest_budget.spend()
        try:
            # Yksi ylimääräinen kertoo, jäikö nimiä listan ulkopuolelle.
            names = laakehaku.fetch_suggestions(_session, prefix, SUGGEST_MAX + 1)
        except Exception:
            app.logger.warning("suggestions failed for %r", prefix, exc_info=True)
            return _no_suggestions()
        payload = {"ehdotukset": names[:SUGGEST_MAX], "kaikki": len(names) <= SUGGEST_MAX}
        _suggest_cache.put(key, payload)
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.get("/api/haku")
def api_search():
    try:
        name = (request.args.get("nimi") or "").strip()
        if not name:
            raise _BadRequest("Anna lääkkeen nimi.")
        if len(name) > 100:
            raise _BadRequest("Liian pitkä hakusana.")
        mg = (request.args.get("mg") or "").strip() or None
        size = (request.args.get("koko") or "").strip() or None
        city = (request.args.get("kaupunki") or "").strip() or None
        pharmacy = (request.args.get("apteekki") or "").strip() or None
        if len(mg or "") > 30 or len(size or "") > 10:
            raise _BadRequest("Liian pitkä vahvuus tai pakkauskoko.")
        if len(city or "") > 100 or len(pharmacy or "") > 200:
            raise _BadRequest("Liian pitkä paikan nimi.")
        if pharmacy and not city:
            raise _BadRequest("Apteekin valinta vaatii kaupungin.")
        lat = _float("lat", None, -90, 90)
        lng = _float("lng", None, -180, 180)
        radius = _float("km", DEFAULT_RADIUS_KM, 0.1, MAX_RADIUS_KM)
        show_all = _flag("kaikki", False)
        interchangeables = _flag("rinnakkaiset", False)
    except _BadRequest as e:
        return jsonify({"error": str(e)}), 400

    if not _rate_limiter.allow(_client_ip()):
        return jsonify({"error": "Liian monta hakua lyhyessä ajassa. Odota hetki ja yritä uudelleen."}), 429

    if city:
        # Paikannetaan vain apteekkiluettelon kaupunkeja: vapaa teksti ei koskaan päädy Nominatimiin.
        # Etäisyydet lasketaan kaupungin keskustasta; jos paikannus ei onnistu, rajaus toimii silti.
        lat, lng = DEFAULT_LAT, DEFAULT_LNG
        known, canonical = _known_city(city)
        if not known and canonical:
            return jsonify({"error": f"Kaupungista '{city}' ei löytynyt yhtään apteekkia."}), 404
        if known:
            try:
                lat, lng, _ = _geocode(canonical)
            except Exception:
                app.logger.warning("geocode failed for city %r, using default centre", canonical)
        place_name = f"{pharmacy}, {city}" if pharmacy else f"{city}, kaikki apteekit"
    elif lat is None or lng is None:
        lat, lng, place_name = DEFAULT_LAT, DEFAULT_LNG, "Jyväskylän keskusta"
    else:
        place_name = "Oma sijaintisi"

    key = (name.casefold(), mg, size, round(lat, 4), round(lng, 4), radius, show_all, interchangeables,
           (city or "").casefold(), (pharmacy or "").casefold())
    cached = _result_cache.get(key)
    if cached is not None:
        return jsonify(cached)

    if _upstream_budget.exhausted():
        app.logger.warning("upstream budget exhausted (%d/h)", UPSTREAM_PER_HOUR)
        return jsonify({"error": "Lääkehaussa on juuri nyt poikkeuksellisen paljon hakuja. Yritä hetken kuluttua uudelleen."}), 503
    if not _search_slots.acquire(timeout=20):
        return jsonify({"error": "Palvelu on ruuhkautunut. Yritä hetken kuluttua uudelleen."}), 503
    try:
        result = laakehaku.search(
            _session, name, mg, size, lat, lng, radius,
            interchangeables=interchangeables,
            show_all=show_all,
            max_packages=MAX_PACKAGES,
            city=city,
            pharmacy=pharmacy,
            fetchers=_FETCHERS,
        )
    except SearchError as e:
        body = {"error": e.message, "packages": [_package(p) for p in e.packages]}
        narrow = _narrow(e, name, mg, size)
        if narrow:
            body["narrow"] = narrow
        return jsonify(body), 404
    except Exception:
        app.logger.exception("search failed")
        return jsonify({"error": "Lääkehakupalvelu ei vastannut. Yritä hetken kuluttua uudelleen."}), 502
    finally:
        _search_slots.release()

    payload = {
        "query": {"nimi": name, "mg": mg, "koko": size, "km": radius, "kaupunki": city, "apteekki": pharmacy,
                  "kaikki": show_all or bool(pharmacy), "rinnakkaiset": interchangeables},
        "location": {"lat": lat, "lng": lng, "name": place_name},
        "package_count": result.package_count,
        "results": [
            {"package": _package(r.package), "pharmacies": [_pharmacy(p) for p in r.pharmacies]}
            for r in result.results
        ],
        "not_in_stock": [_package(p) for p in result.not_in_stock],
        "fetched_at": time.strftime("%H:%M"),
    }
    _result_cache.put(key, payload)
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=True)
