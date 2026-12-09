# RecipAI

Plak de link van een recept en krijg alleen het recept. Geen lange inleiding, geen reclame, en in de maten die jij gebruikt.

- **Werkt met vrijwel elke receptensite**, in elke taal. RecipAI leest de receptgegevens die sites zelf meesturen (JSON-LD en microdata), de JSON van moderne app-sites, en anders de pagina zelf (kopjes als "Ingrediënten", "Zutaten", "Hozzávalók", "材料", ...). Sites die een gewone aanvraag weigeren of het recept pas met JavaScript tonen, opent de server zelf in een eigen headless browser (de *browserhulp*), zonder dat jij iets hoeft te doen. Laat een site ook die niet binnen, dan zoekt RecipAI een bewaarde kopie in het Internet Archive. En lukt dat ook niet, dan stuur je de pagina door vanuit je eigen browser: met *Delen → Naar RecipAI* op de iPhone of de bladwijzer *→ RecipAI* op de computer. Zie [Als een site RecipAI niet binnenlaat](#als-een-site-recipai-niet-binnenlaat).
- **Maten omrekenen** met één schakelaar: metrisch (g, ml, °C, cm) of Amerikaans (cups, oz, °F, inch). Cups bloem worden grammen, niet milliliters: RecipAI kent het gewicht per cup van de gangbare ingrediënten. Temperaturen en vormmaten in de bereiding worden ook omgerekend.
- **Porties aanpassen**, ingrediënten en stappen afvinken, en het scherm aan laten tijdens het koken.
- **Opslaan in je eigen account**, met mapjes in de zijbalk. Recepten sleep je naar een map.
- **Delen** met een link: de ontvanger ziet meteen het recept, zonder account. WhatsApp en dergelijke tonen een voorvertoning met foto.
- **Zelf recepten schrijven**, en elk recept **live bewerken**: het recept ziet eruit zoals altijd, maar je klikt op een tekst en past hem aan. Een vertaling verbeteren, een ingrediënt toevoegen (Enter), een regel weghalen, stappen verslepen, hoeveelheden of porties aanpassen. Je bewerkt de maten zoals je ze ziet (metrisch of US); wat je niet aanraakt blijft precies zoals het was.
- **Automatisch vertalen, met een eigen vertaler**: een Engels, Frans, Pools of Hongaars recept staat meteen in het Nederlands, met een knop "Toon origineel". Met genoeg geheugen verfijnt daarna een eigen taalmodel de vertaling: dat vertaalt het hele recept in één keer en snapt de context ("skinless chicken" wordt "kip zonder vel", "shape into logs" wordt "vorm er langwerpige rolletjes van"). Alles draait op je eigen server: geen DeepL, Google of AI van anderen, er gaat niets naar buiten. Hoeveelheden en maten gaan niet door de vertaler, zodat omrekenen blijft werken. Zie [De eigen vertaler](#de-eigen-vertaler).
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
- met 16 GB geheugen of meer: het taalmodel voor de beste vertaling (llama.cpp met Gemma 3 12B, ±7,3 GB) in `/opt/recipai/taalmodel`, als eigen dienst `recipai-taalmodel` onder een eigen gebruiker, alleen op `127.0.0.1` en met een sleutel;
- de browserhulp: Chromium (via Playwright) in `/opt/recipai/browsers`, als eigen dienst `recipai-browser` onder een eigen gebruiker. Die mag alleen naar publieke adressen (poort 80 en 443), nooit naar het eigen netwerk;
- de server draait als eigen systeemgebruiker op `127.0.0.1`, afgeschermd met systemd;
- elke nacht een back-up van de database (14 dagen bewaard);
- als je wilt: elke 10 minuten de nieuwste versie van GitHub. Wat op `main` staat, staat dus binnen 10 minuten live. Een versie met een fout in de server-code wordt niet neergezet.

Nog een keer draaien werkt de installatie bij; je instellingen blijven bewaard.

Zonder vragen, bijvoorbeeld:

```bash
curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- \
  --domein recipai.rudymedia.nl --cloudflare ja --registratie ja --ai uit --ja
```

Zonder vertaler: `--vertalen nee`. De kwaliteit kiest de installer zelf op basis van het geheugen; zelf kiezen kan met `--vertaler-kwaliteit beste` (met het taalmodel), `hoog` (vloeiender, ±0,8 GB geheugen) of `snel` (±0,4 GB). Het taalmodel kiest de installer ook zelf (`--taalmodel auto`): Gemma 3 12B vanaf 16 GB geheugen en 4 processorkernen. Op een kleinere server blijft de snelle vertaler. Er is ook een klein model (`--taalmodel gemma-3-4b`, ±2,5 GB, vanaf 8 GB geheugen), maar dat is alleen bedoeld om te testen: het verzint soms iets (limoen in plaats van citroen), dus raad ik het niet aan. Uitzetten: `--taalmodel uit`. Zonder browserhulp: `--browserhulp nee`.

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
sudo recipai vertaal --beste "Pat the chicken dry."  # het taalmodel proberen
sudo recipai taalmodel                     # hoe het taalmodel ervoor staat
sudo recipai lees https://...              # een receptpagina uitlezen zoals de app (zo nodig via browserhulp en archief)
sudo recipai lees --archief https://...    # meteen de kopie uit het Internet Archive proberen
sudo recipai-update                        # nu meteen bijwerken
```

Instellingen staan in `/etc/recipai/config` (algemeen) en `/etc/recipai/env` (AI-sleutel, alleen leesbaar voor root). Pas ze aan en draai de installer opnieuw.

Verwijderen: `curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- --verwijder`

## Als een site RecipAI niet binnenlaat

Bij een link probeert RecipAI het in deze volgorde:

1. **Gewoon ophalen**, zoals bij vrijwel alle receptensites.
2. **De browserhulp**: de server opent de pagina in een eigen headless Chromium. Dat helpt bij sites die een gewone aanvraag weigeren of het recept pas met JavaScript op de pagina zetten. De browserhulp doet zich niet anders voor dan hij is en lost geen captcha's op.
3. **Het Internet Archive**: een bewaarde kopie van de pagina op web.archive.org. RecipAI bezoekt de site dan zelf niet; alleen het adres van de pagina gaat naar archive.org. Het recept krijgt de melding "Uit het Internet Archive (versie van …)". Uitzetten kan met `RECIPAI_ARCHIEF=uit` in `/etc/recipai/env`.
4. **Je eigen browser**: lukt het allemaal niet, dan wijst de app je de weg. Je eigen browser stuurt de pagina door zoals jij hem ziet; dat werkt bij elke site.
   - **iPhone en iPad:** een opdracht "Naar RecipAI" in het deelmenu van Safari (eenmalig instellen in de app Opdrachten; de stappen staan in de app bij Instellingen → Recepten doorsturen). Daarna: Delen → Naar RecipAI.
   - **Computer:** sleep de bladwijzer *→ RecipAI* (ook in Instellingen) naar je bladwijzerbalk en klik erop op de receptpagina.

Een doorgestuurde pagina wordt hooguit 10 minuten in het geheugen bewaard onder een code die één keer werkt.

## Hoe het werkt

```
web/                 de website (geen build-stap: gewone HTML, CSS en JavaScript-modules)
  js/app.js          de app: zijbalk, mapjes, slepen, inloggen, delen, editor, instellingen
  js/render.js       een recept tonen (ook gebruikt door de deelpagina)
  js/editor.js       live bewerken: het recept zelf is de editor
  js/units.js        maten lezen, omrekenen en netjes tonen
  js/i18n.js         Nederlands en Engels
server/recipai/      de server (alleen de standaardbibliotheek van Python)
  fetch.py           pagina's veilig ophalen (nooit iets in het eigen netwerk)
  extract.py         het recept uit een pagina halen
  ai.py              optionele AI-hulp
  translate.py       taal herkennen en een recept vertalen (hoeveelheden blijven buiten de vertaler), met cache
  vertaler.py        de eigen vertaler: modellen kiezen, laden, ophalen uit de release
  taalmodel.py       de beste laag: het hele recept met context vertalen via llama.cpp, met controle per regel
  taalmodel.json     welke llama-server en welke modellen, met SHA-256 (vastgepind)
  browserhulp.py     headless Chromium voor lastige sites, achter een eigen poortwachter (alleen publieke adressen)
  archief.py         een bewaarde kopie uit het Internet Archive als de site RecipAI niet binnenlaat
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

### De beste vertaling: een eigen taalmodel

De vertaler hierboven werkt per zin en blijft daardoor soms letterlijk. Daarom is er een tweede laag: een open taalmodel ([Gemma 3](https://ai.google.dev/gemma) via [llama.cpp](https://github.com/ggml-org/llama.cpp)) dat het hele recept in één keer vertaalt, als een Nederlandse kookboekredacteur.

- **Eerst snel, dan beter:** je ziet de snelle vertaling meteen; op de achtergrond vertaalt het taalmodel het hele recept ("· wordt verfijnd…") en daarna verschijnt de betere versie. Sla je het recept intussen op, dan wordt ook de opgeslagen versie bijgewerkt. Lange recepten gaan in stukken, met de titel als context.
- **Maten blijven heel:** maten, temperaturen en afmetingen gaan als code naar het model (`{A}`), zodat het niets kan omrekenen. Per regel wordt gecontroleerd of alle getallen en codes er precies zo in staan, of er geen Engels is blijven staan en of er niets herhaald of weggelaten is. Een regel die niet klopt houdt de snelle vertaling.
- **Getest:** in het lab (zie `lab/llamacpp_proef.py`) kwamen bij Gemma 3 12B 82 en bij 4B 83 van de 86 regels van zeven recepten in vijf talen door de controle. Qwen, EuroLLM en Gemma 2 schreven slechter Nederlands of rekenden maten om ondanks de instructie. Het kleine model verzint vaker iets (een tortilla met varkensvlees, limoen in plaats van citroen); dat is alleen voor tests. Een recept duurt met het grote model op 4 processorkernen 1,5 tot 5 minuten.
- **Eigen release:** llama-server (Linux x64 en arm64) en de modellen staan in de release [`taalmodel-v1`](https://github.com/Rudyh0/recipai/releases/tag/taalmodel-v1), in stukken onder 2 GB; `server/recipai/taalmodel.json` pint de SHA-256 van elk stuk vast. Een onderbroken download gaat verder waar hij was. Gemma valt onder de [Gemma Terms of Use](https://ai.google.dev/gemma/terms) (zie `GEMMA-TERMS.txt` in de release), llama.cpp onder MIT.
- **Rustig voor de andere apps:** de dienst draait met lage prioriteit (Nice, CPUWeight), met een geheugenlimiet en één kern vrij.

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
cd server && python3 -m unittest tests/test_extract.py tests/test_vertaler.py tests/test_taalmodel.py tests/test_browserhulp.py tests/test_doorsturen.py
# de app in een echte browser (Playwright + Chromium): verfijnde vertaling, live editor, doorsturen en het archief
python3 -m pip install -r requirements-browser.txt && python3 -m playwright install chromium
python3 -m unittest tests/test_ui.py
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
