# RecipAI

Plak de link van een recept en krijg alleen het recept. Geen lange inleiding, geen reclame, en in de maten die jij gebruikt.

- **Werkt met vrijwel elke receptensite**, in elke taal. RecipAI leest de receptgegevens die sites zelf meesturen (JSON-LD en microdata), de JSON van moderne app-sites, en anders de pagina zelf (kopjes als "Ingrediënten", "Zutaten", "Hozzávalók", "材料", ...).
- **Maten omrekenen** met één schakelaar: metrisch (g, ml, °C, cm) of Amerikaans (cups, oz, °F, inch). Cups bloem worden grammen, niet milliliters: RecipAI kent het gewicht per cup van de gangbare ingrediënten. Temperaturen en vormmaten in de bereiding worden ook omgerekend.
- **Porties aanpassen**, ingrediënten en stappen afvinken, en het scherm aan laten tijdens het koken.
- **Opslaan in je eigen account**, met mapjes in de zijbalk. Recepten sleep je naar een map.
- **Delen** met een link: de ontvanger ziet meteen het recept, zonder account. WhatsApp en dergelijke tonen een voorvertoning met foto.
- **Zelf recepten schrijven**, en geïmporteerde recepten bewerken.
- **Automatisch vertalen**: een Engels, Duits of Italiaans recept staat meteen in het Nederlands, met een knop "Toon origineel". Hoeveelheden en maten worden niet door de vertaler gehaald, zodat omrekenen blijft werken. Vertalen kan via DeepL (gratis sleutel), een eigen LibreTranslate, of de AI-hulp.
- Nederlands en Engels, donker en licht thema, werkt op telefoon en computer. Op Android kun je RecipAI installeren en recepten er vanuit je browser naartoe *delen*.
- Geen link? Plak de tekst van een recept.
- Optioneel: **AI-hulp** voor pagina's zonder receptgegevens, en om recepten te vertalen (Claude, OpenAI of een eigen model via Ollama).

De vormgeving is die van een AI-chat: een zijbalk met je recepten en mapjes, en in het midden een invoerbalk.

## Installeren op een Ubuntu-server

Eén commando, als root of met sudo (Ubuntu 22.04 of nieuwer):

```bash
curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash
```

De installer vraagt naar het domein (bijvoorbeeld `recipai.rudymedia.nl`), of het via Cloudflare loopt, of bezoekers zelf een account mogen maken, of je AI-hulp wilt en waarmee recepten vertaald moeten worden. Daarna regelt hij:

- nginx en HTTPS (Let's Encrypt, of een eigen certificaat achter Cloudflare in de modus **Full**);
- de website in `/var/www/recipai` en de server in `/opt/recipai` (alleen Python 3 uit Ubuntu, geen extra pakketten);
- de server draait als eigen systeemgebruiker op `127.0.0.1`, afgeschermd met systemd;
- elke nacht een back-up van de database (14 dagen bewaard);
- als je wilt: elke 10 minuten de nieuwste versie van GitHub. Wat op `main` staat, staat dus binnen 10 minuten live. Een versie met een fout in de server-code wordt niet neergezet.

Nog een keer draaien werkt de installatie bij; je instellingen blijven bewaard.

Zonder vragen, bijvoorbeeld:

```bash
curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- \
  --domein recipai.rudymedia.nl --cloudflare ja --registratie ja --ai uit --ja
```

Vertalen met DeepL: `--vertalen deepl --deepl-sleutel ...:fx` (gratis sleutel via [deepl.com/pro-api](https://www.deepl.com/pro-api)). Met een eigen LibreTranslate: `--vertalen libretranslate --libretranslate-url http://127.0.0.1:5000`.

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
  translate.py       taal herkennen en vertalen (DeepL, LibreTranslate of AI), met cache
  db.py              SQLite: accounts, sessies, mapjes, recepten, gedeelde links
  web.py             de JSON-API en de deelpagina's (/r/<code>)
install.sh           de installer
```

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
cd server && python3 -m unittest tests/test_extract.py   # uitlezen
# API end-to-end: zie .github/workflows/test.yml
```

### Getest op echte recepten

`tests/corpus/run_corpus.py` laat RecipAI los op de opgeslagen pagina's van het open-source project [recipe-scrapers](https://github.com/hhursev/recipe-scrapers) (ruim 650 echte receptensites, in tientallen talen) en vergelijkt de uitkomst met hun verwachte antwoord:

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/hhursev/recipe-scrapers /tmp/rs
git -C /tmp/rs sparse-checkout set tests/test_data
python3 tests/corpus/run_corpus.py /tmp/rs/tests/test_data 100 2026 1   # ronde 1 = de eerste 100 willekeurige sites
```

Zonder AI-hulp haalde RecipAI bij de laatste meting 387 van de 400 recepten goed binnen (vier rondes van 100 verschillende sites).
