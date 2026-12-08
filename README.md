# Lääkehaku

**Missä apteekissa lääkettäsi on juuri nyt?**

Kirjoita lääkkeen nimi ja valitse kaupunki. Lääkehaku näyttää heti, missä apteekeissa lääkettä
on hyllyssä ja onko apteekki auki. 

### 👉 Kokeile: [laakehaku.ajdev.fi](https://laakehaku.ajdev.fi)

Ei kirjautumista, ei asennusta, ei mainoksia. Toimii puhelimella ja tietokoneella.

## Mihin tätä tarvitaan?

Lääkkeissä on jatkuvasti saatavuuskatkoja. Jos omaa lääkettä ei löydy lähiapteekista, edessä on
helposti soittokierros tai turha ajomatka. Lääkehaku tarkistaa koko kaupungin apteekit yhdellä
haulla, joten tiedät jo kotona, minne kannattaa lähteä.

## Näin haet

1. **Kirjoita lääkkeen nimi**, esimerkiksi *Burana*. Nimeä ei tarvitse muistaa kokonaan: kahden
   kirjaimen jälkeen kentän alle tulee lista nimistä, jotka alkavat kirjoittamallasi tavalla.
2. **Valitse kaupunki**, tai paina *Käytä sijaintiani*, niin haku tehdään lähialueeltasi
   valitsemallasi säteellä (2–50 km).
3. **Paina Hae.**

Jos lääkkeestä on monta vahvuutta tai pakkauskokoa, voit rajata hakua yhdellä painalluksella.
Kohdasta *Tarkenna hakua* voit myös antaa vahvuuden ja pakkauskoon itse, jolloin haku nopeutuu.

## Mitä tuloksista näkee

Jokaisesta apteekista, jossa lääkettä on:

- **onko apteekki auki juuri nyt** ja tämän päivän aukioloaika
- **osoite ja etäisyys**: osoitetta painamalla aukeaa kartta
- **puhelinnumero**: puhelimella painallus soittaa suoraan apteekkiin

Lisäksi:

- **Rinnakkaisvalmisteet saa mukaan yhdellä valinnalla.** Rastita hakukentän alta ”Myös
  rinnakkaisvalmisteet”, niin näet samalla, missä on vastaavaa vaihtokelpoista valmistetta.
  Oletuksena haetaan vain kirjoittamaasi valmistetta.
- **Voit katsoa yhtä tiettyä apteekkia.** Valitse oma apteekkisi, niin näet sen tilanteen
  jokaisesta pakkauksesta.
- **Haun voi jakaa.** Haku tallentuu sivun osoitteeseen, joten voit lähettää linkin läheiselle
  tai tallentaa sen kirjanmerkiksi.
- **Jos lääkettä ei ole missään**, se sanotaan selvästi, ja voit laajentaa hakua toiseen
  kaupunkiin tai isommalle säteelle.

## Hyvä tietää

- Varastotiedot tulevat Apteekkariliiton lääkehakupalvelusta, samasta lähteestä kuin
  [apteekki.fi](https://www.apteekki.fi):n lääkehaussa. Apteekit ilmoittavat tiedot itse, ja ne
  voivat olla hetken vanhoja. **Varmista saatavuus soittamalla apteekkiin ennen kuin lähdet
  matkaan.**
- Kaupunki tarkoittaa apteekin osoitteen postitoimipaikkaa. Esimerkiksi Palokan ja Vaajakosken
  apteekit löytyvät omilla nimillään, eivät Jyväskylän alta.
- Lääkehaku on itsenäinen projekti, ei Apteekkariliiton tai minkään apteekin palvelu.

## Komentorivillä

Saman haun voi tehdä myös päätteessä:

    python -m pip install -r requirements.txt

    python laakehaku.py burana 400 30                         # nimi, vahvuus, pakkauskoko
    python laakehaku.py burana 400 -p palokka                 # haku Palokan ympäristöstä
    python laakehaku.py ozempic 1 --km 50                     # laajempi hakusäde
    python laakehaku.py burana 400 30 --kaupunki Jyväskylä    # kaupungin kaikki apteekit

Oletuksena haetaan 15 km:n säteeltä Jyväskylän keskustasta. Kaikki valitsimet näet komennolla
`python laakehaku.py --help`. Windowsissa mukana on `laake.bat`, jolla saman voi kirjoittaa
lyhyemmin: `laake burana 400 30`.

## Oma asennus

Haluatko pyörittää palvelua itse tai kehittää sitä?

    pip install -r requirements.txt
    python web.py                      # http://127.0.0.1:8000

Docker Compose -pystytys on hakemistossa `deploy/`, ja asetukset on selitetty tiedostossa
`deploy/.env.example`. Testit ajetaan komennolla `python -m pytest` (vaatii lisäksi
`requirements-dev.txt`:n paketit) tai ilman paikallista Pythonia: `docker build --target test .`
