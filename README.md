# laakehaku

Näyttää, missä apteekeissa lääke on juuri nyt varastossa. Tieto haetaan Apteekkariliiton
lääkehakupalvelusta (sama lähde kuin apteekki.fi:n lääkehaussa). Kaksi käyttöliittymää samalle
hakulogiikalle (`laakehaku.py`):

- **Verkkosivu** https://laakehaku.ajdev.fi (`web.py`, Flask). Lääke, vahvuus ja pakkauskoko,
  sitten kaupunki ja halutessa yksi sen apteekeista. Ilman apteekkivalintaa näytetään kaikki
  kaupungin apteekit.
- **Komentorivi** (`laake ...`), alla.

## Verkkosivu

    GET /                 lomake ja tulokset
    GET /api/haku         JSON: nimi, mg, koko, kaupunki, apteekki, kaikki=1, rinnakkaiset=0
                          (tai säteellä: paikka tai lat+lng, km)
    GET /api/apteekit     kaikki apteekit (nimi, kaupunki, osoite) lomakkeen valintalistoihin
    GET /healthz

"Kaupunki" on osoitteen postitoimipaikka (esim. Palokka ja Vaajakoski ovat omia kaupunkejaan,
eivät Jyväskylän alla). Etäisyydet lasketaan kaupungin keskustasta. Kun yksi apteekki on valittu,
sen tilanne näytetään jokaiselle pakkaukselle (Kyllä / Ei / Ei tietoa).

Paikallinen ajo ilman Dockeria: `pip install -r requirements.txt && python web.py`
(http://127.0.0.1:8000). Tuotantokuva: `Dockerfile` (gunicorn), testit `docker build --target test .`.
Esimerkki Docker Compose -pystytyksestä on hakemistossa `deploy/`; käytön rajat (hakuja per IP,
maarajaus, bottien esto) asetetaan ympäristömuuttujilla, jotka on lueteltu tiedostossa
`deploy/.env.example`.

## Komentorivi

    laake burana 400 30            # nimi, vahvuus (mg), pakkauskoko
    laake burana 400               # pelkkä vahvuus
    laake ozempic 1 --km 50        # laajempi hakusäde
    laake burana 400 -p palokka    # toinen sijainti paikannimellä
    laake burana 400 30 --kaikki   # näytä myös apteekit, joissa EI ole varastossa
    laake burana 400 30 --ei-rinnakkaisia   # vain nimetty valmiste, ei rinnakkaisvalmisteita
    laake burana 400 30 --kaupunki Jyväskylä                              # kaupungin kaikki apteekit
    laake burana 400 30 --kaupunki Jyväskylä --apteekki "Kuokkalan apteekki"   # yksi apteekki

Oletussijainti on Jyväskylän keskusta ja hakusäde 15 km. Sijainnin voi antaa
paikan nimenä tai osoitteena (`-p palokka`, `-p "Kauppakatu 1, Jyväskylä"`,
`-p helsinki`) tai koordinaatteina (`--lat 62.24 --lng 25.75`). Paikannimi
muutetaan koordinaateiksi OpenStreetMapin Nominatim-palvelulla.

Pelkällä nimellä haetaan kaikki pakkaukset. Vahvuus ja pakkauskoko nopeuttavat
hakua, koska jokainen pakkaus on oma pyyntönsä palveluun.

Oletuksena näytetään vain apteekit, joissa tuote on varastossa, ja pakkaukset,
joita ei ole missään, listataan yhdellä rivillä lopussa. Valitsin `--kaikki`
näyttää jokaisen apteekin hakusäteellä (Kyllä / Ei / Ei tietoa).

Tulosteessa on rivi per apteekki: varastossa, etäisyys, nimi, auki nyt /
sulkeutuu / suljettu, tämän päivän aukioloaika, puhelin ja osoite.

Varastotieto on apteekkien itse ilmoittamaa ja voi olla hetken vanhaa, joten
varmista saatavuus apteekista ennen kuin lähdet hakemaan.

## Asennus

    python -m pip install requests beautifulsoup4 lxml

`laake.bat` on tässä kansiossa. Jotta komento `laake` toimii joka kansiosta,
lisää tämä kansio PATH-ympäristömuuttujaan tai aja `laake.bat` koko polullaan.

## Testit

    python -m pip install -r requirements.txt -r requirements-dev.txt
    python -m pytest

Tai ilman paikallista Pythonia: `docker build --target test .`
