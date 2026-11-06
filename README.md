# laakehaku

Komentorivityökalu, joka näyttää missä apteekeissa lääke on juuri nyt varastossa.
Tieto haetaan Apteekkariliiton lääkehakupalvelusta (sama lähde kuin apteekki.fi:n lääkehaussa).

## Käyttö

    laake burana 400 30            # nimi, vahvuus (mg), pakkauskoko
    laake burana 400               # pelkkä vahvuus
    laake ozempic 1 --km 50        # laajempi hakusäde
    laake burana 400 -p palokka    # toinen sijainti paikannimellä
    laake burana 400 30 --kaikki   # näytä myös apteekit, joissa EI ole varastossa
    laake burana 400 30 --ei-rinnakkaisia   # vain nimetty valmiste, ei rinnakkaisvalmisteita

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

    python -m pip install requests beautifulsoup4

`laake.bat` on tässä kansiossa. Jotta komento `laake` toimii joka kansiosta,
lisää tämä kansio PATH-ympäristömuuttujaan tai aja `laake.bat` koko polullaan.

## Testit

    python -m pip install pytest
    python -m pytest
