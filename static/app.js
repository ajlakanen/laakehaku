(function () {
  "use strict";
  var form = document.getElementById("haku");
  var tila = document.getElementById("tila");
  var tulokset = document.getElementById("tulokset");
  var haeNappi = document.getElementById("hae");
  var meneillaan = null;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function fmtKm(km) {
    if (km < 1) return Math.round(km * 1000) + " m";
    return km.toFixed(1).replace(".", ",") + " km";
  }

  // Palvelinvika näytetään punaisena. Muu (ei löytynyt, liian monta hakua) on tavallinen ilmoitus.
  function naytaVirhe(msg, vakava) {
    tila.textContent = "";
    tila.appendChild(el("div", vakava ? "virhe" : "ilmoitus", msg));
  }

  // Pakkauksia on liikaa tai mikään ei täsmää: tarjotaan vahvuudet tai koot painikkeina.
  function naytaRajaus(r, params) {
    tila.textContent = "";
    var box = el("div", "rajaus");
    box.appendChild(el("h2", null, r.otsikko));
    box.appendChild(el("p", null, r.teksti));
    if (r.kentta && r.vaihtoehdot.length) {
      var rivi = el("div", "rajaus-valinnat");
      r.vaihtoehdot.forEach(function (v) {
        var b = el("button", "pilleri", v.nimi);
        b.type = "button";
        b.addEventListener("click", function () {
          var p = new URLSearchParams(params.toString());
          p.set(r.kentta, v.arvo);
          (r.tyhjenna || []).forEach(function (k) { p.delete(k); });
          taytaLomake(p);
          hae(p, true);
        });
        rivi.appendChild(b);
      });
      box.appendChild(rivi);
    }
    tila.appendChild(box);
  }

  function apteekkiRivi(p) {
    var luokka = p.stock === "Kyllä" ? "on" : p.stock === "Ei" ? "ei" : "eitietoa";
    var li = el("li", "apteekki " + luokka);
    var nimi = el("div", "nimi", p.name);
    nimi.appendChild(el("span", "varasto", p.stock === "Kyllä" ? "Varastossa" : p.stock === "Ei" ? "Ei varastossa" : "Ei tietoa"));
    li.appendChild(nimi);

    var aukiolo = el("div", "aukiolo");
    var tilaLuokka = p.open_status === "Avoinna nyt" ? "auki" : p.open_status === "Sulkeutuu pian" ? "sulkeutuu" : "suljettu";
    var tilaTeksti = p.open_status === "Avoinna nyt" ? "Auki nyt" : p.open_status === "Sulkeutuu pian" ? "Sulkeutuu pian" : "Suljettu";
    aukiolo.appendChild(el("span", tilaLuokka, tilaTeksti));
    if (p.hours_today) aukiolo.appendChild(el("span", "tunnit", p.hours_today));
    li.appendChild(aukiolo);

    var osoite = el("div", "osoite");
    if (p.address) {
      var a = el("a", null, p.address);
      a.href = "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(p.name + ", " + p.address);
      a.target = "_blank"; a.rel = "noopener";
      osoite.appendChild(a);
    }
    osoite.appendChild(el("span", "km", fmtKm(p.distance_km)));
    li.appendChild(osoite);

    var puhelin = el("div", "puhelin");
    if (p.phone) {
      var tel = el("a", null, p.phone);
      tel.href = "tel:" + p.phone.replace(/[^\d+]/g, "");
      puhelin.appendChild(tel);
    }
    li.appendChild(puhelin);
    return li;
  }

  // Lääkettä ei ole missään haetuista apteekeista: selkeä toteamus ja seuraavat askeleet.
  function naytaEiVarastossa(data) {
    var q = data.query;
    var n = data.not_in_stock.length;
    var box = el("section", "eiole");
    box.appendChild(el("h2", null, q.kaupunki ? "Ei varastossa kaupungissa " + q.kaupunki : "Ei varastossa " + q.km + " km säteellä"));
    var haettu = [q.nimi, q.mg, q.koko ? "pakkauskoko " + q.koko : null].filter(Boolean).join(", ");
    box.appendChild(el("p", null,
      (q.kaupunki ? "Yhdessäkään kaupungin apteekissa" : "Yhdessäkään apteekissa " + q.km + " km säteellä") +
      " ei ole juuri nyt hakemaasi lääkettä (" + haettu + ")."));

    var toimet = el("div", "eiole-toimet");
    var naytaKaikki = el("button", "pilleri", "Näytä apteekit silti");
    naytaKaikki.type = "button";
    naytaKaikki.addEventListener("click", function () {
      kaikkiValinta.checked = true;
      naytaTarkennus(true);
      hae(lomakkeenParametrit(), true);
    });
    toimet.appendChild(naytaKaikki);
    if (q.kaupunki) {
      var vaihda = el("button", "pilleri", "Vaihda kaupunkia");
      vaihda.type = "button";
      vaihda.addEventListener("click", function () {
        kaupunkiKentta.focus();
        try { kaupunkiKentta.showPicker(); } catch (e) { /* vanha selain: kohdistus riittää */ }
      });
      toimet.appendChild(vaihda);
    } else {
      var isompi = Array.prototype.map.call(form.elements.km.options, function (o) { return Number(o.value); })
        .filter(function (km) { return km > q.km; }).sort(function (a, b) { return a - b; })[0];
      if (isompi) {
        var laajenna = el("button", "pilleri", "Hae " + isompi + " km säteeltä");
        laajenna.type = "button";
        laajenna.addEventListener("click", function () {
          form.elements.km.value = String(isompi);
          hae(lomakkeenParametrit(), true);
        });
        toimet.appendChild(laajenna);
      }
    }
    box.appendChild(toimet);

    var lista = el("details", "eiole-pakkaukset");
    lista.appendChild(el("summary", null, n === 1 ? "Tarkistettu 1 pakkaus" : "Tarkistetut " + n + " pakkausta"));
    var ul = el("ul");
    data.not_in_stock.forEach(function (p) { ul.appendChild(el("li", null, p.name)); });
    lista.appendChild(ul);
    box.appendChild(lista);
    box.appendChild(el("p", "eiole-aika", "Tiedot haettu klo " + data.fetched_at + "."));
    tulokset.appendChild(box);
  }

  function naytaTulokset(data) {
    tulokset.textContent = "";
    var q = data.query;
    var yhteenveto = el("p", "yhteenveto");
    var rivit = data.results.reduce(function (n, r) { return n + r.pharmacies.length; }, 0);
    var missa = q.kaupunki ? data.location.name : data.location.name + ", " + q.km + " km säteellä";
    yhteenveto.textContent = missa + ". " +
      data.package_count + (data.package_count === 1 ? " pakkaus haettu, " : " pakkausta haettu, ") +
      (q.kaikki ? rivit + " apteekkiriviä." : rivit + " apteekkia, joissa on varastossa.") +
      " Tiedot haettu klo " + data.fetched_at + ".";
    if (!data.results.length && data.not_in_stock.length) { naytaEiVarastossa(data); return; }
    tulokset.appendChild(yhteenveto);

    if (!data.results.length && !data.not_in_stock.length) {
      tulokset.appendChild(el("p", "tyhja", q.kaupunki ? "Ei apteekkeja kaupungissa " + q.kaupunki + "." : "Ei apteekkeja " + q.km + " km säteellä."));
    }

    data.results.forEach(function (r) {
      var osio = el("section", "pakkaus");
      var h = el("h2", null, r.package.name);
      if (r.package.prescription) h.appendChild(el("span", "lappu", r.package.prescription));
      h.appendChild(el("small", null, "Vnr " + r.package.vnr));
      osio.appendChild(h);
      var ul = el("ul", "apteekit");
      r.pharmacies.forEach(function (p) { ul.appendChild(apteekkiRivi(p)); });
      osio.appendChild(ul);
      tulokset.appendChild(osio);
    });

    if (data.not_in_stock.length) {
      var box = el("div", "eiolemissaan");
      var n = data.not_in_stock.length;
      var missaEi = q.kaupunki ? "yhdessäkään apteekissa kaupungissa " + q.kaupunki : "yhdessäkään apteekissa " + q.km + " km säteellä";
      box.appendChild(el("p", null, (n === 1 ? "Yhtä pakkausta" : n + " pakkausta") + " ei ole varastossa " + missaEi +
        (data.results.length ? "." : ". Kokeile toista kaupunkia tai näytä myös apteekit, joissa ei ole varastossa.")));
      var ul2 = el("ul");
      data.not_in_stock.forEach(function (p) { ul2.appendChild(el("li", null, p.name)); });
      box.appendChild(ul2);
      tulokset.appendChild(box);
    }
  }

  function lomakkeenParametrit() {
    var fd = new FormData(form);
    var params = new URLSearchParams();
    var kentat = sijainti ? ["nimi", "mg", "koko", "km"] : ["nimi", "mg", "koko", "kaupunki", "apteekki"];
    if (sijainti) { params.set("lat", sijainti.lat); params.set("lng", sijainti.lng); }
    kentat.forEach(function (k) {
      var v = (fd.get(k) || "").toString().trim();
      if (v) params.set(k, v);
    });
    if (!fd.get("rinnakkaiset")) params.set("rinnakkaiset", "0");
    if (kaikkiValinta.checked && !params.get("apteekki")) params.set("kaikki", "1");
    return params;
  }

  function hae(params, pushUrl) {
    if (meneillaan) meneillaan.abort();
    var ctrl = new AbortController();
    meneillaan = ctrl;
    haeNappi.disabled = true;
    tila.textContent = "";
    tila.appendChild(el("span", "haetaan", "Haetaan saatavuutta apteekeista, tämä voi kestää puolisen minuuttia…"));
    if (pushUrl) history.pushState(null, "", "?" + params.toString());

    fetch("/api/haku?" + params.toString(), { signal: ctrl.signal })
      .then(function (r) { return r.json().then(function (data) { return { ok: r.ok, status: r.status, data: data }; }); })
      .then(function (res) {
        if (ctrl !== meneillaan) return;
        if (!res.ok) {
          tulokset.textContent = "";
          if (res.data.narrow) naytaRajaus(res.data.narrow, params);
          else naytaVirhe(res.data.error || "Haku epäonnistui.", res.status >= 500);
          return;
        }
        tila.textContent = "";
        naytaTulokset(res.data);
      })
      .catch(function (e) {
        if (e.name === "AbortError") return;
        naytaVirhe("Yhteys palveluun katkesi. Yritä uudelleen.", true);
      })
      .then(function () { if (ctrl === meneillaan) { haeNappi.disabled = false; meneillaan = null; } });
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    hae(lomakkeenParametrit(), true);
  });

  // Apteekkiluettelo: kaupunkien ehdotuslista ja kaupungin apteekit valintaan.
  var luettelo = null;
  var kaupunkiKentta = form.elements.kaupunki;
  var apteekkiValinta = form.elements.apteekki;
  var kaikkiValinta = form.elements.kaikki;

  // Oma sijainti: kaupungin ja apteekin tilalle tulee säde. Koordinaatit pyöristetään noin sataan metriin.
  var sijainti = null;
  var sijaintiNappi = document.getElementById("sijainti");
  var sijaintiViesti = document.getElementById("sijainti-viesti");
  var kaupunkiRivi = document.getElementById("paikka-kaupunki");
  var sijaintiRivi = document.getElementById("paikka-sijainti");

  function asetaSijainti(coords) {
    sijainti = coords;
    kaupunkiRivi.hidden = !!coords;
    sijaintiRivi.hidden = !coords;
    apteekkiValinta.hidden = !!coords;
    sijaintiNappi.textContent = coords ? "Hae kaupungin mukaan" : "Käytä sijaintiani";
    sijaintiViesti.textContent = "";
    if (coords) { apteekkiValinta.value = ""; paivitaKaikkiValinta(); }
  }

  sijaintiNappi.addEventListener("click", function () {
    if (sijainti) { asetaSijainti(null); return; }
    if (!navigator.geolocation || !window.isSecureContext) {
      sijaintiViesti.textContent = "Selain ei anna sijaintia tälle sivulle. Sijainti toimii vain suojatulla https-yhteydellä.";
      return;
    }
    sijaintiNappi.disabled = true;
    sijaintiViesti.textContent = "Haetaan sijaintia…";
    navigator.geolocation.getCurrentPosition(function (pos) {
      sijaintiNappi.disabled = false;
      asetaSijainti({ lat: pos.coords.latitude.toFixed(3), lng: pos.coords.longitude.toFixed(3) });
    }, function (err) {
      sijaintiNappi.disabled = false;
      sijaintiViesti.textContent = err.code === 1
        ? "Sijainnin käyttö on estetty selaimen asetuksissa. Salli se tai valitse kaupunki."
        : "Sijaintia ei saatu. Yritä uudelleen tai valitse kaupunki.";
    }, { timeout: 10000, maximumAge: 300000 });
  });

  // Tarkennukset: pilleri avaa ja sulkee paneelin.
  var tarkennaNappi = document.getElementById("tarkenna-nappi");
  var tarkennaPaneeli = document.getElementById("tarkenna");
  function naytaTarkennus(auki) {
    tarkennaPaneeli.hidden = !auki;
    tarkennaNappi.setAttribute("aria-expanded", auki ? "true" : "false");
  }
  // Suljettu paneeli tarkoittaa, ettei tarkennuksia ole: sulkeminen palauttaa kentät oletuksiin,
  // jotta piiloon jäänyt vahvuus tai koko ei rajaa seuraavaa hakua.
  function tyhjennaTarkennus() {
    form.elements.mg.value = "";
    form.elements.koko.value = "";
    form.elements.rinnakkaiset.checked = true;
    kaikkiValinta.checked = false;
    paivitaKaikkiValinta();
  }
  tarkennaNappi.addEventListener("click", function () {
    var avataan = tarkennaPaneeli.hidden;
    if (!avataan) tyhjennaTarkennus();
    naytaTarkennus(avataan);
  });

  function paivitaApteekit(valittu) {
    var haluttu = kaupunkiKentta.value.trim().toLowerCase();
    var nykyinen = valittu != null ? valittu : apteekkiValinta.value;
    apteekkiValinta.textContent = "";
    var kaikki = document.createElement("option");
    kaikki.value = "";
    kaikki.textContent = "Kaikki apteekit";
    apteekkiValinta.appendChild(kaikki);
    if (!luettelo) { apteekkiValinta.value = nykyinen; return; }
    var omat = luettelo.pharmacies.filter(function (p) { return p.city.toLowerCase() === haluttu; });
    omat.forEach(function (p) {
      var o = document.createElement("option");
      o.value = p.name; o.textContent = p.name;
      apteekkiValinta.appendChild(o);
    });
    if (haluttu && !omat.length) kaikki.textContent = "Ei apteekkeja tällä kaupungilla";
    else kaikki.textContent = omat.length ? "Kaikki apteekit (" + omat.length + ")" : "Kaikki apteekit";
    apteekkiValinta.value = nykyinen;
    if (apteekkiValinta.value !== nykyinen) apteekkiValinta.value = "";
    paivitaKaikkiValinta();
  }

  function paivitaKaikkiValinta() {
    // Yhden apteekin tilanne näytetään aina joka pakkaukselle.
    if (apteekkiValinta.value) { kaikkiValinta.checked = true; kaikkiValinta.disabled = true; }
    else kaikkiValinta.disabled = false;
  }

  fetch("/api/apteekit").then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
    if (!data) return;
    luettelo = data;
    var valittu = kaupunkiKentta.value;
    kaupunkiKentta.textContent = "";
    data.cities.forEach(function (c) { var o = document.createElement("option"); o.value = c; o.textContent = c; kaupunkiKentta.appendChild(o); });
    asetaKaupunki(valittu);
    paivitaApteekit();
  }).catch(function () {});

  function asetaKaupunki(nimi) {
    // Valikossa on vain luettelon kaupungit: lisää puuttuva (esim. osoitteesta tullut) omana vaihtoehtonaan.
    var loytyi = Array.prototype.some.call(kaupunkiKentta.options, function (o) { return o.value === nimi; });
    if (!loytyi) { var o = document.createElement("option"); o.value = nimi; o.textContent = nimi; kaupunkiKentta.appendChild(o); }
    kaupunkiKentta.value = nimi;
  }

  kaupunkiKentta.addEventListener("change", function () { paivitaApteekit(""); });
  apteekkiValinta.addEventListener("change", paivitaKaikkiValinta);

  function taytaLomake(params) {
    ["nimi", "mg", "koko"].forEach(function (k) { form.elements[k].value = params.get(k) || ""; });
    asetaKaupunki(params.get("kaupunki") || "Jyväskylä");
    if (!params.get("kaupunki") && params.get("lat") && params.get("lng")) {
      asetaSijainti({ lat: params.get("lat"), lng: params.get("lng") });
      var km = params.get("km") || "10";
      var kmValinta = form.elements.km;
      if (!Array.prototype.some.call(kmValinta.options, function (o) { return o.value === km; })) {
        var ko = document.createElement("option"); ko.value = km; ko.textContent = km + " km säteellä"; kmValinta.appendChild(ko);
      }
      kmValinta.value = km;
    } else asetaSijainti(null);
    paivitaApteekit(params.get("apteekki") || "");
    if (params.get("apteekki") && apteekkiValinta.value !== params.get("apteekki")) {
      // Luettelo ei ole vielä latautunut: lisää valinta väliaikaisesti, jotta osoitteen haku toimii.
      var o = document.createElement("option"); o.value = params.get("apteekki"); o.textContent = params.get("apteekki");
      apteekkiValinta.appendChild(o); apteekkiValinta.value = params.get("apteekki");
    }
    form.elements.rinnakkaiset.checked = params.get("rinnakkaiset") !== "0";
    form.elements.kaikki.checked = params.get("kaikki") === "1" || !!params.get("apteekki");
    paivitaKaikkiValinta();
    if (params.get("mg") || params.get("koko") || params.get("rinnakkaiset") === "0" || params.get("kaikki") === "1") {
      naytaTarkennus(true);
    }
  }

  function lataaOsoitteesta() {
    var params = new URLSearchParams(location.search);
    if (params.get("nimi")) { taytaLomake(params); hae(params, false); }
    else { tulokset.textContent = ""; tila.textContent = ""; }
  }
  window.addEventListener("popstate", lataaOsoitteesta);
  lataaOsoitteesta();
  if (!form.elements.nimi.value) form.elements.nimi.focus();
})();
