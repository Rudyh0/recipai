# RecipAI

Plak de link van een recept en krijg alleen het recept. Geen lange inleiding, geen reclame, en in de maten die jij gebruikt.

- **Werkt met vrijwel elke receptensite**, in elke taal. RecipAI leest de receptgegevens die sites zelf meesturen (JSON-LD en microdata), de JSON van moderne app-sites, en anders de pagina zelf (kopjes als "Ingrediënten", "Zutaten", "Hozzávalók", "材料", ...).
- **Maten omrekenen** met één schakelaar: metrisch (g, ml, °C, cm) of Amerikaans (cups, oz, °F, inch). Cups bloem worden grammen, niet milliliters: RecipAI kent het gewicht per cup van de gangbare ingrediënten. Temperaturen en vormmaten in de bereiding worden ook omgerekend.
- **Porties aanpassen**, ingrediënten en stappen afvinken, en het scherm aan laten tijdens het koken.
- **Opslaan in je eigen account**, met mapjes in de zijbalk. Recepten sleep je naar een map.
- **Delen** met een link: de ontvanger ziet meteen het recept, zonder account. WhatsApp en dergelijke tonen een voorvertoning met foto.
- **Zelf recepten schrijven**, en geïmporteerde recepten bewerken.
- **Automatisch vertalen, met een eigen vertaler**: een Engels, Frans, Pools of Hongaars recept staat meteen in het Nederlands, met een knop "Toon origineel". De vertaler draait op je eigen server: geen DeepL, Google of AI van anderen, er gaat niets naar buiten. Hoeveelheden en maten gaan niet door de vertaler, zodat omrekenen blijft werken. Zie [De eigen vertaler](#de-eigen-vertaler).
- Nederlands en Engels, donker en licht thema, werkt op telefoon en computer. Op Android kun je RecipAI installeren en recepten er vanuit je browser naartoe *delen*.
- Geen link? Plak de tekst van een recept.
- Optioneel: **AI-hulp** voor de zeldzame pagina's zonder herkenbaar recept (Claude, OpenAI of een eigen model via Ollama). Standaard uit; RecipAI heeft het niet nodig.

De vormgeving is die van een AI-chat: een zijbalk met je recepten en mapjes, en in het midden een invoerbalk.

## Installeren op een Ubuntu-server

Eén commando, als root of met sudo (Ubuntu 22.04 of nieuwer):

```bash
curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash
```

De installer vraagt naar het domein (bijvoorbeeld `recipai.rudymedia.nl`), of het via Cloudflare loopt, of bezoekers zelf een account mogen maken, of je AI-hulp wilt en of de eigen vertaler erop moet. Daarna regelt hij:

- nginx en HTTPS (Let's Encrypt, of een eigen certificaat achter Cloudflare in de modus **Full**);
- de website in `/var/www/recipai` en de server in `/opt/recipai` (Python 3 uit Ubuntu; alleen de vertaler krijgt een eigen omgeving in `/opt/recipai/venv` met `ctranslate2` en `sentencepiece`);
- de taalmodellen van de vertaler in `/var/lib/recipai/modellen`, opgehaald uit de release van RecipAI zelf en gecontroleerd met een SHA-256;
- de server draait als eigen systeemgebruiker op `127.0.0.1`, afgeschermd met systemd;
- elke nacht een back-up van de database (14 dagen bewaard);
- als je wilt: elke 10 minuten de nieuwste versie van GitHub. Wat op `main` staat, staat dus binnen 10 minuten live. Een versie met een fout in de server-code wordt niet neergezet.

Nog een keer draaien werkt de installatie bij; je instellingen blijven bewaard.

Zonder vragen, bijvoorbeeld:

```bash
curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- \
  --domein recipai.rudymedia.nl --cloudflare ja --registratie ja --ai uit --ja
```

Zonder vertaler: `--vertalen nee`. De kwaliteit kiest de installer zelf op basis van het geheugen; zelf kiezen kan met `--vertaler-kwaliteit hoog` (vloeiender, ±0,8 GB geheugen) of `snel` (±0,4 GB).

Met AI-hulp via Claude: `--ai anthropic --ai-sleutel sk-ant-...`. Met Ollama op dezelfde server: `--ai openai --ai-url http://127.0.0.1:11434/v1 --ai-model llama3.1`.

### Samen met de Duitse streken en Marble Tycoon

RecipAI kan op dezelfde server staan:

- alles heet `recipai` (mappen, systemd-diensten, nginx-bestand, systeemgebruiker);
- de server krijgt een eigen poort vanaf 8820 en slaat de poorten van de andere apps over;
- het nginx-bestand bevat geen standaardsite, dus het vangnet van de Duitse streken blijft werken;
- de installer weigert het domein van een andere app, of een domein dat al door een andere site wordt gebruikt;
- staan poort 80/443 alleen open voor Cloudflare, dan laat de installer dat zo.

### Beheer

```bash
sudo recipai gebruikers                    # alle accounts
sudo recipai wachtwoord iemand@voorbeeld.nl  # nieuw wachtwoord (er is geen mailserver nodig)
sudo recipai verwijder-gebruiker iemand@voorbeeld.nl
sudo recipai backup                        # nu meteen een back-up
sudo recipai logboek                       # meekijken in het logboek
sudo recipai vertaler                      # welke taalmodellen er zijn
sudo recipai vertaler haal alles           # alle talen alvast ophalen (anders gebeurt dat zodra nodig)
sudo recipai vertaal "Faites fondre le beurre."   # de vertaler proberen
sudo recipai-update                        # nu meteen bijwerken
```

Instellingen staan in `/etc/recipai/config` (algemeen) en `/etc/recipai/env` (AI-sleutel, alleen leesbaar voor root). Pas ze aan en draai de installer opnieuw.

Verwijderen: `curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- --verwijder`

## Hoe het werkt

```
web/                 de website (geen build-stap: gewone HTML, CSS en JavaScript-modules)
  js/app.js          de app: zijbalk, mapjes, slepen, inloggen, delen, editor, instellingen
  js/render.js       een recept tonen (ook gebruikt door de deelpagina)
  js/units.js        maten lezen, omrekenen en netjes tonen
  js/i18n.js         Nederlands en Engels
server/recipai/      de server (alleen de standaardbibliotheek van Python)
  fetch.py           pagina's veilig ophalen (nooit iets in het eigen netwerk)
  extract.py         het recept uit een pagina halen
  ai.py              optionele AI-hulp
  translate.py       taal herkennen en een recept vertalen (hoeveelheden blijven buiten de vertaler), met cache
  vertaler.py        de eigen vertaler: modellen kiezen, laden, ophalen uit de release
  keukentaal.py      keukentermen, beschermcodes en Nederlandse correcties
  db.py              SQLite: accounts, sessies, mapjes, recepten, gedeelde links
  web.py             de JSON-API en de deelpagina's (/r/<code>)
install.sh           de installer
```

## De eigen vertaler

RecipAI vertaalt met [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT)-modellen van de Universiteit van Helsinki (licentie CC-BY 4.0), omgezet naar [CTranslate2](https://github.com/OpenNMT/CTranslate2) zodat ze snel op een gewone processor draaien. Alles gebeurt op je eigen server.

- **Route:** de meeste talen gaan eerst naar het Engels en dan naar het Nederlands; daar zijn de beste modellen voor. Welk model per taal het beste werkt is getest (zie `lab/`); modellen die bij het omzetten kapot gingen worden niet gebruikt.
- **Keukentaal:** een woordenlijst met ruim 400 keukentermen (*all-purpose flour* → bloem, *baking soda* → zuiveringszout, *skillet* → koekenpan) wordt vooraf vastgezet met codes die het model ongemoeid laat, net als maten, temperaturen en breuken. Achteraf corrigeren regels typische fouten (*whisk* → klop, *Lijn een bakplaat* → Bekleed een bakplaat).
- **Twee meningen:** bij kwaliteit `hoog` vertalen een groot en een klein model elke zin, en per zin wint de vertaling met de beste keukentermen en zonder achtergebleven Engels.
- **Veilig:** een zin die ontspoort (herhalingen, onzin) of een ongepast woord oplevert krijgt een tweede kans met een ander model; lukt dat niet, dan blijft het origineel staan.
- **Snel genoeg:** een recept duurt een paar seconden en wordt daarna bewaard; dezelfde vertaling is dan meteen klaar.
- **Gemeten:** op willekeurige Engelse bereidingszinnen die nooit gebruikt zijn om de regels te maken, kwam 92–94% van de keukentermen goed in het Nederlands terug.

De modellen staan in de release [`vertaalmodellen-v1`](https://github.com/Rudyh0/recipai/releases/tag/vertaalmodellen-v1) van deze repo (gebouwd met de workflow *Lab - vertaalmodellen*). Een andere plek kan met `RECIPAI_MODELLEN_URL`.

Beveiliging in het kort: wachtwoorden met scrypt, sessies in een HttpOnly-cookie, bescherming tegen CSRF, snelheidslimieten op inloggen en uitlezen, een strenge Content-Security-Policy, en de server kan geen adressen in het eigen netwerk ophalen (ook niet via doorverwijzingen).

## Lokaal draaien en testen

```bash
cd server
python3 -m recipai serveer --db /tmp/recipai.db --poort 8800 --web ../web
# open http://127.0.0.1:8800
```

Tests:

```bash
node --test tests/units.test.mjs                 # omrekenen van maten
cd server && python3 -m unittest tests/test_extract.py tests/test_vertaler.py   # uitlezen en de vertaler
# met echte modellen:
python3 -m pip install -r requirements-vertaler.txt
RECIPAI_MODELLEN=/tmp/modellen python3 -m recipai modellen --haal en-nl gmw-gmw-big de-en fr-en
RECIPAI_MODELLEN=/tmp/modellen python3 -m unittest tests/test_vertaler_echt.py
# API end-to-end: zie .github/workflows/test.yml
```

### Getest op echte recepten

Twee testsets, allebei zonder AI-hulp:

- **recipe-scrapers** (`tests/corpus/run_corpus.py`): de opgeslagen pagina's van het open-source project [recipe-scrapers](https://github.com/hhursev/recipe-scrapers), ruim 650 receptensites in tientallen talen, met hun verwachte antwoord. Vier rondes van 100 sites: 99, 100, 94 en 96 goed.
- **Live testcorpus** (workflow *Lab - testcorpus*): 1667 nieuwe pagina's van 446 sites, vers opgehaald en vergeleken met wat recipe-scrapers ervan maakt. Met `--alle-paginas` krijgt elke ronde 100 pagina's die nog niet eerder getest zijn. Zo kun je eerlijk meten: eerst de ronde draaien, dan pas kijken en verbeteren.

```bash
python3 tests/corpus/run_corpus.py /tmp/rs/tests/test_data 100 2026 1            # recipe-scrapers, ronde 1
python3 tests/corpus/run_corpus.py /tmp/testcorpus 100 1 6 --alle-paginas        # live corpus, ronde 6 (nog nieuw)
```

Op het live corpus scoorden vijf nieuwe rondes de eerste keer 99, 97, 95, 94 en 96 van de 100. Na algemene verbeteringen halen alle vijf 100%, op drie gevallen na waarin de verwachting zelf niet klopt (en één testpagina zonder recept, die niet meetelt). Die drie staan met de reden in `tests/corpus/beoordeling.json` en worden apart gemeld.
