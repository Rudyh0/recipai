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
- **Foto's van een kookboek, PDF's en Word-bestanden** worden een recept. Maak een foto van een bladzijde (of een paar), of kies een PDF, `.docx`, `.doc`, `.odt`, `.rtf` of tekstbestand. RecipAI zet de bladzijde recht, leest de tekst (OCR, op je eigen server), herkent titel, porties, tijden, ingrediënten en stappen, ook in twee kolommen. Breuktekens (½ ¼ ¾ ⅓) worden apart nagekeken, omdat OCR zich daar het vaakst vergist. Daarna zie je het recept naast de foto, met elke regel waar RecipAI twijfelde geel gemarkeerd. Zie [Foto's, PDF's en Word](#fotos-pdfs-en-word).
- **Dinermodus**: met de schakelaar boven de invoerbalk plan je een heel diner. Voorgerecht, hoofdgerecht, nagerecht en gangen die je zelf toevoegt, elk met een link, tekst, een foto of bestand, of een recept uit je eigen receptenboek. Voor het aantal personen dat je opgeeft. Met één **slimme boodschappenlijst** voor het hele diner: hetzelfde ingrediënt uit verschillende recepten wordt één regel, ook als het net anders heet ("2 teentjes knoflook", "3 knoflookteentjes" en "1 clove garlic" zijn samen 6 teentjes knoflook). Hoeveelheden tellen op, per afdeling van de winkel, met afvinken, kopiëren en delen. Met een account blijft het diner bewaard.
- **Huishouden**: nodig je huisgenoten uit (op e-mailadres van hun account, of met een link die je deelt via WhatsApp, mail of waar je maar wilt; daarmee kan iemand ook eerst een account maken). In de zijbalk staan dan onder je eigen recepten de uitklapbare **Recepten van je huishouden**, en ze doen mee bij het zoeken en bij het plannen van een diner. Een recept van een ander kun je bewerken: dat bewaart een kopie in je eigen recepten, het origineel blijft zoals het was. Je zit in één huishouden tegelijk; wie het beheert kan leden verwijderen, en iedereen kan eruit stappen.
- **Dobbelsteen**: naast de verzendknop. Kies voorgerecht, hoofdgerecht, nagerecht, snack of bakken, en RecipAI pakt een willekeurig gerecht uit je eigen recepten en die van anderen op je server. Van een ander zie je niet van wie het is (ook de notities blijven weg); bewaren of bewerken zet een kopie in je eigen receptenboek. Hetzelfde gerecht bij meer mensen telt één keer, en wat je net zag komt pas terug als je alles gehad hebt. Wil je niet dat anderen jouw recepten zo tegenkomen, zet het dan uit bij Instellingen.
- **Zoeken in je receptenboek** op naam, ingrediënt, bereidingstijd, gang (voorgerecht, hoofdgerecht, ...), soort (pasta, pizza, soep, curry, ...), keuken (Italiaans, Spaans, Grieks, ...) en dieet. De labels bedenkt RecipAI zelf; in de editor pas je ze aan.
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
- vanaf een server met 8 GB geheugen: het taalmodel voor de beste vertaling (llama.cpp met Gemma 4 E4B, ±5 GB; vanaf 16 GB en 4 kernen Gemma 4 12B, ±7,1 GB) in `/opt/recipai/taalmodel`, als eigen dienst `recipai-taalmodel` onder een eigen gebruiker, alleen op `127.0.0.1` en met een sleutel;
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

Foto's lezen staat aan vanaf 1,2 GB geheugen (uitzetten: `--lezen nee`); PDF's met tekst en Word-bestanden lezen gaat altijd. Zonder vertaler: `--vertalen nee`. De kwaliteit kiest de installer zelf op basis van het geheugen; zelf kiezen kan met `--vertaler-kwaliteit beste` (met het taalmodel), `hoog` (vloeiender, ±0,8 GB geheugen) of `snel` (±0,4 GB). Het taalmodel kiest de installer ook zelf (`--taalmodel auto`): Gemma 4 12B vanaf 16 GB geheugen en 4 processorkernen, anders Gemma 4 E4B vanaf een server met 8 GB (7 GB vrij te gebruiken) en 2 kernen. Zelf kiezen kan met `--taalmodel gemma-4-12b` of `--taalmodel gemma-4-e4b` (dat is ook op een grote server een goede keus als je de verfijnde vertaling sneller wilt). Op een kleinere server blijft de snelle vertaler. Stond het taalmodel bij een eerdere installatie uit omdat er toen niets paste (vroeger was 16 GB nodig), draai de installer dan opnieuw: hij vraagt het nu opnieuw. Uitzetten: `--taalmodel uit`. Zonder browserhulp: `--browserhulp nee`.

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
sudo recipai bestand foto.jpg              # een recept uit foto's, PDF of Word lezen, zoals de app
sudo recipai bestand --test                # controleren dat foto's lezen werkt
sudo recipai-update                        # nu meteen bijwerken
```

Instellingen staan in `/etc/recipai/config` (algemeen) en `/etc/recipai/env` (AI-sleutel, alleen leesbaar voor root). Pas ze aan en draai de installer opnieuw.

Verwijderen: `curl -fsSL https://raw.githubusercontent.com/Rudyh0/recipai/main/install.sh | sudo bash -s -- --verwijder`

## Als een site RecipAI niet binnenlaat

Bij een link probeert RecipAI het in deze volgorde:

1. **Gewoon ophalen**, zoals bij vrijwel alle receptensites.
2. **De browserhulp**: de server opent de pagina in een eigen headless Chromium. Dat helpt bij sites die een gewone aanvraag weigeren of het recept pas met JavaScript op de pagina zetten. De browserhulp doet zich niet anders voor dan hij is en lost geen captcha's op.
3. **Het Internet Archive**: een bewaarde kopie van de pagina op web.archive.org. RecipAI bezoekt de site dan zelf niet; alleen het adres van de pagina gaat naar het archief. Meestal is één aanvraag genoeg: het archief stuurt zelf door naar de nieuwste kopie. Staat daar geen recept in (bijvoorbeeld een cookiemuur), dan neemt RecipAI de nieuwste kopie die wel goed was. Tussen twee aanvragen zit altijd even tijd. Zegt het archief "te veel aanvragen", dan laat RecipAI het zo lang met rust als het archief vraagt (anders een kwartier, en bij elke volgende weigering op rij het dubbele, tot twee uur) en zegt de app hoe lang dat nog duurt; dat telt alle aanvragen vanaf het adres van je server. Weert het archief de server al langer, dan zegt de app sinds wanneer: open de kopie dan in je eigen browser en stuur hem door. Het recept krijgt de melding "Uit het Internet Archive (versie van …)". Uitzetten kan met `RECIPAI_ARCHIEF=uit` in `/etc/recipai/env`.
4. **Je eigen browser**: lukt het allemaal niet, dan wijst de app je de weg. Je eigen browser stuurt de pagina door zoals jij hem ziet; dat werkt bij elke site.
   - **iPhone en iPad:** een opdracht "Naar RecipAI" in het deelmenu van Safari (eenmalig instellen in de app Opdrachten; de stappen staan in de app bij Instellingen → Recepten doorsturen). Daarna: Delen → Naar RecipAI.
   - **Computer:** sleep de bladwijzer *→ RecipAI* (ook in Instellingen) naar je bladwijzerbalk en klik erop op de receptpagina.

Een doorgestuurde pagina wordt hooguit 10 minuten in het geheugen bewaard onder een code die één keer werkt.

## Foto's, PDF's en Word

Alles gebeurt op je eigen server; er gaat geen foto of bestand naar een dienst van anderen.

- **Foto's** (JPEG, PNG; een iPhone-foto zet je browser zelf om): de bladzijde wordt gezocht en rechtgetrokken (ook als je hem schuin fotografeert), de belichting egaal gemaakt (schaduw van je hand of van de rug van het boek), en een foto op zijn kant wordt gedraaid. Dan leest PP-OCR (de modellen van PaddleOCR, Apache-2.0, via RapidOCR op onnxruntime) de tekst. Meerdere foto's tegelijk worden één recept (bijvoorbeeld een recept over twee bladzijden).
- **Breuken**: elk breukteken wordt apart uitgesneden; teller, breukstreep en noemer worden los gevonden en de cijfers los gelezen. Daarnaast vaste verbeteringen voor bekende vergissingen ("½ 1 melk" is ½ l melk, "11/2" is 1 1/2, "250 9" is 250 g, "EI" is El).
- **Opbouw**: de titel is de grootste tekst bovenaan (ook over twee regels), kolommen worden apart gelezen, een ingrediënt dat over twee regels loopt wordt weer één regel, en stappen worden gesplitst op nummers en witregels.
- **Nakijken**: na het lezen zie je het recept in de editor naast de foto. Elke regel waar de OCR twijfelde, staat geel gemarkeerd tot je hem aanraakt. Hoeveelheden staan precies zoals in het boek (nog niet omgerekend), zodat je ze makkelijk vergelijkt.
- **Delen aanwijzen**: ging de opbouw mis (een onderschrift bij de ingrediënten, een kopje als ingrediënt), dan trek je bij het nakijken zelf kaders op de foto: titel, ingrediënten, bereiding, en eventueel porties, bereidingstijd, kooktijd, omschrijving of tip. RecipAI haalt dan precies die stukken uit de gelezen bladzijde en zet ze op hun plek; wat je niet aanwijst, blijft zoals het was. Een kader mag ruw zijn: een regel die het kader raakt, telt helemaal mee (tot de kolomgoot).
- **PDF**: tekst met de plek op de pagina (Poppler), zodat kolommen en kopjes net zo herkend worden; gescande pagina's gaan door de OCR. **Word** (`.docx`, en `.doc` via antiword), **OpenDocument**, **RTF** en tekst: kopjes, opsommingen en genummerde lijsten tellen mee.

Getest op 120 nagemaakte kookboekfoto's (40 recepten in het Nederlands, Engels, Duits en Frans, in drie opmaken, met breuktekens, kopregels en paginanummers): als scan, als gewone foto en als slechte foto (scheef, schaduw, gebogen bladzijde, onscherp). Hoeveelheden fout: 0 bij scans, 0 bij gewone foto's en 2 bij slechte foto's (allebei gemarkeerd). Ingrediëntregels letterlijk goed: 98%, 95% en 91%; de rest scheelt vooral een spatie of leesteken. Op een gewone processor duurt een bladzijde 5 tot 10 seconden.

## Hoe het werkt

```
web/                 de website (geen build-stap: gewone HTML, CSS en JavaScript-modules)
  js/app.js          de app: zijbalk, mapjes, slepen, inloggen, delen, editor, instellingen
  js/render.js       een recept tonen (ook gebruikt door de deelpagina)
  js/editor.js       live bewerken: het recept zelf is de editor
  js/units.js        maten lezen, omrekenen en netjes tonen
  js/i18n.js         Nederlands en Engels
  js/diner.js        de dinermodus: gangen, personen, bewaren
  js/aanwijzen.js    zelf op de foto aanwijzen waar titel, ingrediënten en bereiding staan
  js/huishouden.js   huishouden: uitnodigen (e-mail of link), leden, elkaars recepten in de zijbalk
  js/dobbelsteen.js  dobbelsteen: een willekeurig gerecht van een soort, van jezelf of (zonder naam) van een ander
  js/versie.js       nieuwe versie op de server? dan ververst de app zich (of toont een knop als je iets onaf hebt)
  js/duur.js         tijden invullen in uren en minuten
  js/boodschappen.js de slimme boodschappenlijst (zelfde ingrediënten samen, hoeveelheden optellen, afdelingen)
  js/zoeken.js       zoeken in je receptenboek (tijd, gang, soort, keuken, dieet)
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
  labels.py          labels voor het zoeken: soort, keuken, gang, dieet (en de tijd)
  ocr.py             foto's lezen: rechtzetten, PP-OCR, breuken nakijken, twijfel markeren
  structuur.py       van tekstregels (met hun plek op de pagina) naar een recept
  bestanden.py       foto's, PDF, Word, OpenDocument, RTF en tekst; het lezen loopt op de achtergrond
  keukentaal.py      keukentermen, beschermcodes en Nederlandse correcties
  db.py              SQLite: accounts, sessies, mapjes, recepten, diners, gedeelde links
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

De vertaler hierboven werkt per zin en blijft daardoor soms letterlijk. Daarom is er een tweede laag: een open taalmodel ([Gemma 4](https://ai.google.dev/gemma) via [llama.cpp](https://github.com/ggml-org/llama.cpp)) dat het hele recept in één keer vertaalt, als een Nederlandse kookboekredacteur.

- **Eerst snel, dan beter:** je ziet de snelle vertaling meteen; op de achtergrond vertaalt het taalmodel het hele recept ("· wordt verfijnd…") en daarna verschijnt de betere versie. Sla je het recept intussen op, dan wordt ook de opgeslagen versie bijgewerkt. Lange recepten gaan in stukken, met de titel als context.
- **Maten blijven heel:** maten, temperaturen en afmetingen gaan als code naar het model (`{A}`), zodat het niets kan omrekenen. Per regel wordt gecontroleerd of alle getallen en codes er precies zo in staan, of er geen Engels is blijven staan en of er niets herhaald of weggelaten is. Een regel die niet klopt houdt de snelle vertaling.
- **Regels overgeslagen?** Laat het model regels weg (soms de titel en alle ingrediënten), dan vraagt RecipAI die nog een keer apart, met de titel erbij.
- **Getest:** het lab (`lab/llamacpp_proef.py`) vertaalt zeven recepten in vijf talen en vergelijkt de uitkomst met Nederlandse referentievertalingen (`lab/referenties.json`, chrF: hoe hoger, hoe dichter bij een goede vertaling). Op 4 processorkernen:

  | Model | chrF | Tijd per recept | Download |
  |---|---|---|---|
  | snelle vertaler (OPUS-MT) | 65 | een paar seconden | ±0,6 GB |
  | Gemma 4 E4B | 74 | ±40 s | ±5 GB |
  | Gemma 3 12B (het vorige model) | 74 | ±2 min | ±7,3 GB |
  | Gemma 4 12B | 75 | ±1,7 min | ±7,1 GB |

  Gemma 4 E4B is dus even goed als het vorige model, maar drie keer zo snel en met de helft van het geheugen. TranslateGemma (4B en 12B), Gemma 4 E2B en EuroLLM 9B scoorden lager of waren trager; Qwen en Gemma 2 schreven eerder al slechter Nederlands of rekenden maten om. (Met de oude vraag aan het model haalde Gemma 3 12B 72: de vraag noemt nu hoeveel regels er terug moeten komen en laat zien hoe een stap in de gebiedende wijs gaat.)
- **Eigen release:** llama-server (Linux x64 en arm64) en Gemma 4 staan in de release [`taalmodel-v2`](https://github.com/Rudyh0/recipai/releases/tag/taalmodel-v2), Gemma 3 (voor installaties die dat al hebben) in [`taalmodel-v1`](https://github.com/Rudyh0/recipai/releases/tag/taalmodel-v1), in stukken onder 2 GB; `server/recipai/taalmodel.json` pint de SHA-256 van elk stuk vast. Een onderbroken download gaat verder waar hij was. Gemma 4 valt onder Apache 2.0, Gemma 3 onder de [Gemma Terms of Use](https://ai.google.dev/gemma/terms) (zie `GEMMA-TERMS.txt` in `taalmodel-v1`), llama.cpp onder MIT.
- **Rustig voor de andere apps:** de dienst draait met lage prioriteit (Nice, CPUWeight), met een geheugenlimiet en één kern vrij, en zonder extra cache van oude vragen. Op een server onder 16 GB blijven de gewichten in het modelbestand (`--no-repack`): Gemma 4 E4B gebruikt dan ±0,5 GB eigen geheugen in plaats van ±3 GB (de rest is het modelbestand, dat het systeem kan vrijgeven als het krap wordt), en is maar een paar procent trager.

Beveiliging in het kort: wachtwoorden met scrypt, sessies in een HttpOnly-cookie, bescherming tegen CSRF, snelheidslimieten op inloggen en uitlezen, een strenge Content-Security-Policy, en de server kan geen adressen in het eigen netwerk ophalen (ook niet via doorverwijzingen).

## Lokaal draaien en testen

```bash
cd server
python3 -m recipai serveer --db /tmp/recipai.db --poort 8800 --web ../web
# open http://127.0.0.1:8800
```

Tests:

```bash
node --test tests/units.test.mjs tests/boodschappen.test.mjs tests/duur.test.mjs tests/aanwijzen.test.mjs tests/begroeting.test.mjs   # maten, boodschappenlijst en tijden
cd server && python3 -m unittest tests/test_extract.py tests/test_vertaler.py tests/test_taalmodel.py tests/test_browserhulp.py tests/test_doorsturen.py tests/test_diners.py tests/test_huishouden.py tests/test_dobbelsteen.py tests/test_bestanden.py tests/test_installer.py
# foto's lezen (OCR):
python3 -m pip install -r requirements-lezen.txt && RECIPAI_OCR_VERPLICHT=1 python3 -m unittest tests/test_bestanden.py
# de app in een echte browser (Playwright + Chromium): verfijnde vertaling, live editor, doorsturen, het archief,
# de dinermodus, zoeken en een kookboekfoto uploaden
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
