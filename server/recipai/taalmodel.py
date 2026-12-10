"""De beste laag van de eigen vertaler: een lokaal taalmodel (llama.cpp, op deze server) dat het hele recept in één keer
vertaalt, met de context erbij. Zo wordt "skinless chicken" "kip zonder vel" en "shape into cylinders" "vorm er
langwerpige rolletjes van", in plaats van woord-voor-woord.

Het model draait als eigen dienst (llama-server) op 127.0.0.1; adres in RECIPAI_TAALMODEL_URL. Alles blijft op de
server: geen diensten van anderen. Wat het model teruggeeft wordt per regel gecontroleerd (getallen, lengte,
herhalingen, achtergebleven brontaal); een regel die niet door de controle komt, krijgt de snelle vertaling.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request

from . import keukentaal

TAALNAAM = {"en": "Engels", "de": "Duits", "fr": "Frans", "es": "Spaans", "it": "Italiaans", "pt": "Portugees",
            "nl": "Nederlands", "sv": "Zweeds", "da": "Deens", "no": "Noors", "nb": "Noors", "fi": "Fins",
            "pl": "Pools", "cs": "Tsjechisch", "sk": "Slowaaks", "hu": "Hongaars", "ro": "Roemeens", "el": "Grieks",
            "tr": "Turks", "ru": "Russisch", "uk": "Oekraïens", "hr": "Kroatisch", "sl": "Sloveens", "bg": "Bulgaars",
            "ja": "Japans", "zh": "Chinees", "ko": "Koreaans", "ca": "Catalaans", "id": "Indonesisch", "vi": "Vietnamees",
            "th": "Thais", "ar": "Arabisch", "he": "Hebreeuws", "lt": "Litouws", "lv": "Lets", "et": "Ests"}

SYSTEEM = (
    "Je bent een ervaren vertaler en redacteur van Nederlandse kookboeken. Je vertaalt recepten naar natuurlijk, "
    "idiomatisch Nederlands, zoals het in een goed Nederlands kookboek of op Allerhande zou staan.\n"
    "Regels:\n"
    "1. Vertaal de betekenis in de context van het recept, niet woord voor woord. Gebruik de gangbare Nederlandse "
    "keukentermen. Voorbeelden: 'skinless chicken' = kip zonder vel; 'boneless' = zonder bot; 'lightly beaten egg' = "
    "losgeklopt ei; 'ground beef' = rundergehakt; 'shape into logs/cylinders' = vorm er langwerpige rolletjes van; "
    "'crusty bread' = knapperig brood; 'heavy cream' = slagroom; 'all-purpose flour' = bloem; 'zest' = rasp (de schil); "
    "'Bräter' = braadpan; 'papier sulfurisé' = bakpapier; 'pâte feuilletée' = bladerdeeg; 'porcini' = eekhoorntjesbrood; 'baking soda' = "
    "zuiveringszout (niet bakpoeder); 'baking powder' = bakpoeder; 'do not overmix' = niet te lang mengen.\n"
    "Werkwoorden in een stap: 'Pat the fish dry' = 'Dep de vis droog'; 'Sear the steaks' = 'Schroei de steaks dicht'; "
    "'Deglaze with the wine' = 'Blus af met de wijn'; 'Whisk in the butter' = 'Klop de boter erdoor'; "
    "'Fold in the egg whites' = 'Spatel de eiwitten erdoor'; 'Simmer for 20 minutes' = 'Laat 20 minuten zachtjes koken'; "
    "'Season with salt and pepper' = 'Breng op smaak met peper en zout'.\n"
    "2. Een code tussen accolades, zoals {A} of {B}, staat voor een maat, temperatuur of afmeting. Zet elke code "
    "ongewijzigd op de juiste plek in je vertaling. Andere getallen (minuten, aantallen) blijven precies zoals ze zijn: "
    "reken niets om en bedenk geen hoeveelheden die er niet staan.\n"
    "3. Elke regel begint met een nummer tussen vierkante haken. Geef precies dezelfde regels terug, met hetzelfde "
    "nummer en alleen de vertaling erachter. Vertaal alleen wat er staat: voeg geen woorden, ingrediënten of uitleg "
    "toe ('6 huevos' wordt '6 eieren', niet 'grote eieren, losgeklopt') en laat niets weg.\n"
    "4. Ingrediënten kort en zonder lidwoord (bijv. 'grote eieren, losgeklopt'). Stappen in de gebiedende wijs, met "
    "het werkwoord vooraan ('Verwarm de oven voor op ...', 'Schroei het vlees dicht', nooit 'Dichtschroeien het vlees'); "
    "ook als de brontaal een hele werkwoordsvorm gebruikt ('Die Zwiebeln schälen und würfeln' = 'Pel de uien en snijd "
    "ze in blokjes'). "
    "Kopjes kort ('Voor de saus').\n"
    "5. Eigennamen van gerechten mag je laten staan als er geen gangbare Nederlandse naam is (bijv. soutzoukakia).\n"
    "6. Geef altijd alle regels terug, van elk onderdeel (titel, ingrediënten en bereiding), in dezelfde volgorde.\n"
    "\nVoorbeeld (alleen om de vorm te laten zien; vertaal de echte regels zelfstandig):\n"
    "TITEL\n[1] Easy apple tart\nINGREDIËNTEN\n[2] puff pastry\n[3] apples, thinly sliced\n"
    "BEREIDING\n[4] Bake the tart at {A} until the edges are golden.\n[5] Roll the dough out to a {B} rectangle.\n"
    "Het antwoord daarop:\n"
    "[1] Makkelijke appeltaart\n[2] bladerdeeg\n[3] appels, in dunne plakjes\n"
    "[4] Bak de taart op {A} tot de randen goudbruin zijn.\n[5] Rol het deeg uit tot een rechthoek van {B}."
)

_KOPPEN = {"titel": "TITEL", "tekst": "BESCHRIJVING", "ingr": "INGREDIËNTEN", "kop": None, "stap": "BEREIDING"}


def maak_vraag(items, bron, doel="nl", context=None):
    """items: lijst van (soort, tekst). Geeft de gebruikersvraag met genummerde regels, per onderdeel gegroepeerd.
    context: de titel van het recept, als die niet in dit stuk zit (lange recepten gaan in stukken)."""
    regels, vorige = [], None
    if context:
        titel = re.sub(r"\s+", " ", context).strip()
        regels.append(f'(Dit is een deel van het recept "{titel}".)')
    for i, (soort, tekst) in enumerate(items, 1):
        sectie = _KOPPEN.get(soort)
        if soort == "kop":
            # een kopje hoort bij het onderdeel waar het staat (ingrediënten of bereiding)
            sectie = vorige
        if sectie and sectie != vorige:
            regels.append(f"\n{sectie}")
            vorige = sectie
        regel = re.sub(r"\s+", " ", tekst).strip()
        regels.append(f"[{i}] {regel}")
    taal = TAALNAAM.get(bron, "de brontaal")
    doeltaal = "het Nederlands" if doel == "nl" else "het Engels"
    n = len(items)
    alles = f"Geef alle {n} regels terug, van [1] tot en met [{n}], elk met alleen de vertaling." if n > 1 else \
        "Geef de regel terug met alleen de vertaling."
    return f"Vertaal dit recept uit het {taal} naar {doeltaal}. {alles}\n" + "\n".join(regels)


def lees_antwoord(tekst, n):
    """Haal de vertaalde regels uit het antwoord. Geeft een lijst van n teksten (None als een regel ontbreekt)."""
    tekst = re.sub(r"(?s)<think>.*?</think>", "", tekst or "")
    uit = [None] * n
    for ln in tekst.splitlines():
        m = re.match(r"^\s*(?:[-*]\s*)?\[(\d{1,3})\]\s*(.*\S)\s*$", ln)
        if m and 1 <= int(m.group(1)) <= n and uit[int(m.group(1)) - 1] is None:
            uit[int(m.group(1)) - 1] = m.group(2).strip().strip("*").strip()
    return uit


# ----------------------------------------------------------------------------- maten beschermen
# Een groot taalmodel "helpt" graag door om te rekenen (400°F -> 200°C, 1 lb -> 450 gram). Dat doet de app al zelf,
# afhankelijk van de keuze metrisch/US. Daarom gaan maten, temperaturen en afmetingen als code naar het model.

_AFMETING = re.compile(r"(?<![\w/])\d+(?:[.,]\d+)?\s*[x×]\s*\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)?"
                       r"(?:\s*-?\s*(?:inch(?:es)?\b|in\.|cm\b|mm\b|\"|″))?", re.I)
_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_CODE = re.compile(r"\{\s*([A-Za-z])\s*\}")


def bescherm(tekst):
    """Vervang maten door codes {A}, {B}, ... (in leesvolgorde). Geeft (tekst met codes, lijst van maten)."""
    gevonden = []
    for patroon in (_AFMETING, keukentaal._MAAT):  # afmetingen eerst: "9x13-inch" is één maat
        for m in patroon.finditer(tekst):
            if not any(m.start() < eind and begin < m.end() for begin, eind in gevonden):
                gevonden.append((m.start(), m.end()))
    gevonden = sorted(gevonden)[:len(_LETTERS)]
    delen, maten, pos = [], [], 0
    for i, (begin, eind) in enumerate(gevonden):
        delen += [tekst[pos:begin], "{" + _LETTERS[i] + "}"]
        maten.append(tekst[begin:eind])
        pos = eind
    delen.append(tekst[pos:])
    return "".join(delen), maten


def herstel(tekst, maten):
    """Zet de maten terug. Elke code moet er precies één keer staan, anders is de regel niet te vertrouwen (None)."""
    tekst = _CODE.sub(lambda m: "{" + m.group(1).upper() + "}", tekst)
    tekst = re.sub(r"\{\s*(\d+(?:[.,/]\d+)?)\s*\}", r"\1", tekst)  # een gewoon getal tussen accolades gezet
    for i, maat in enumerate(maten):
        code = "{" + _LETTERS[i] + "}"
        if tekst.count(code) != 1:
            return None
        tekst = tekst.replace(code, maat)
    if _CODE.search(tekst) or ("{" in tekst and not any("{" in m for m in maten)) or ("}" in tekst and not any("}" in m for m in maten)):
        return None
    return tekst


# ----------------------------------------------------------------------------- controle per regel

_BREUKEN = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_GETAL = re.compile(r"\d+(?:[.,]\d+)?(?:/\d+)?")


def _getallen(t):
    for k, v in _BREUKEN.items():
        t = t.replace(k, " " + v)
    return sorted(x.replace(",", ".") for x in _GETAL.findall(t))


def controleer(bron, uit, brontaal, doel="nl", kaal=None, soort=None):
    """Is deze vertaalde regel bruikbaar? Geeft de (opgeschoonde) regel terug of None.
    kaal: de vertaling met de maten nog als code (voor de controle op achtergebleven Engels).
    soort: bij een titel uit een andere taal dan het Engels mag de naam van het gerecht blijven staan."""
    if not uit:
        return None
    uit = uit.strip().strip('"').strip()
    if not uit or uit.startswith("[") or len(uit) > 3 * len(bron) + 40:
        return None
    if _getallen(bron) != _getallen(uit):
        return None  # een getal veranderd, verdwenen of verzonnen (bijv. °F omgerekend): niet vertrouwen
    if re.search(r"(\b\w+\b)(?:\W+\1\b){3,}", uit) or (len(bron) > 25 and len(uit) < 0.35 * len(bron)):
        return None  # herhaling of een stuk kwijt
    if brontaal != doel and len(bron) > 12 and uit.strip().lower() == bron.strip().lower() \
            and not (soort == "titel" and brontaal != "en"):
        return None  # niet vertaald (een gerecht als "Tarte fine aux pommes" mag zijn naam houden)
    if doel == "nl" and brontaal == "en" and keukentaal.engels_over(_CODE.sub(" ", kaal) if kaal else uit) >= 2:
        return None  # nog Engels in de zin
    try:
        keukentaal.nabewerk(uit, [], bron, brontaal, doel)  # zelfde vangnet als de snelle vertaler (scheldwoorden e.d.)
    except keukentaal.Mislukt:
        return None
    return uit


# ----------------------------------------------------------------------------- de dienst aanspreken

class TaalmodelFout(Exception):
    pass


def beschikbaar():
    return bool(os.environ.get("RECIPAI_TAALMODEL_URL"))


def naam():
    """Naam van het model (voor de cache: een ander model = opnieuw vertalen)."""
    return os.environ.get("RECIPAI_TAALMODEL_NAAM", "lokaal")


def stijl():
    """Hoe het model gevraagd wil worden. "chat": een gewoon chatmodel, met uitleg over keukentermen en de regels.
    "translategemma": een model dat alleen vertaalt (TranslateGemma) en zijn eigen, vaste opdracht kent."""
    s = os.environ.get("RECIPAI_TAALMODEL_STIJL", "").strip().lower()
    if s in ("chat", "translategemma"):
        return s
    return "translategemma" if "translategemma" in naam().lower() else "chat"


# Engelse taalnamen, zoals TranslateGemma ze in zijn opdracht kent
TAAL_EN = {"en": "English", "nl": "Dutch", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese",
           "sv": "Swedish", "da": "Danish", "no": "Norwegian", "nb": "Norwegian Bokmål", "fi": "Finnish", "pl": "Polish",
           "cs": "Czech", "sk": "Slovak", "hu": "Hungarian", "ro": "Romanian", "el": "Greek", "tr": "Turkish", "ru": "Russian",
           "uk": "Ukrainian", "hr": "Croatian", "sl": "Slovenian", "bg": "Bulgarian", "ja": "Japanese", "zh": "Chinese",
           "ko": "Korean", "ca": "Catalan", "id": "Indonesian", "vi": "Vietnamese", "th": "Thai", "ar": "Arabic",
           "he": "Hebrew", "lt": "Lithuanian", "lv": "Latvian", "et": "Estonian"}


def translategemma_prompt(regels, bron, doel="nl"):
    """De vaste opdracht van TranslateGemma (uit zijn eigen sjabloon), met de genummerde regels als tekst."""
    b, d = TAAL_EN.get(bron, bron), TAAL_EN.get(doel, doel)
    tekst = "\n".join(regels)
    opdracht = (f"You are a professional {b} ({bron}) to {d} ({doel}) translator. Your goal is to accurately convey the meaning "
                f"and nuances of the original {b} text while adhering to {d} grammar, vocabulary, and cultural sensitivities.\n"
                f"Produce only the {d} translation, without any additional explanations or commentary. Please translate "
                f"the following {b} text into {d}:\n\n\n{tekst}")
    return f"<start_of_turn>user\n{opdracht}<end_of_turn>\n<start_of_turn>model\n"


_SLOT = threading.Lock()  # één recept tegelijk: het model gebruikt alle processorkernen al


STUK = 3000  # tekens per vraag: past ruim in het geheugen van het model (8192 tokens), ook met een lang antwoord


def stukken(items, max_tekens=None):
    """Deel een lang recept op in stukken van hooguit max_tekens (een regel wordt nooit doorgeknipt)."""
    max_tekens = max_tekens or STUK
    uit, huidig, n = [], [], 0
    for it in items:
        if huidig and n + len(it[1]) > max_tekens:
            uit.append(huidig)
            huidig, n = [], 0
        huidig.append(it)
        n += len(it[1])
    if huidig:
        uit.append(huidig)
    return uit


def _stel_vraag(items, beschermd, bron, doel, context, timeout):
    """Stuur de genummerde regels naar het model; geeft het antwoord als tekst."""
    max_tokens = min(4096, 128 + sum(len(t) for _, t in items))
    if stijl() == "translategemma":
        # Alleen de genummerde regels (met de codes voor maten), in de vaste opdracht van het model
        regels = ["[%d] %s" % (i, re.sub(r"\s+", " ", b).strip()) for i, (b, _) in enumerate(beschermd, 1)]
        pad, body = "/completion", {"prompt": translategemma_prompt(regels, bron, doel), "temperature": 0, "top_p": 1,
                                    "repeat_penalty": 1.05, "cache_prompt": True, "n_predict": max_tokens,
                                    "stop": ["<end_of_turn>"]}
    else:
        berichten = [{"role": "system", "content": SYSTEEM},
                     {"role": "user", "content": maak_vraag([(s, b) for (s, _), (b, _) in zip(items, beschermd)], bron, doel, context)}]
        pad, body = "/v1/chat/completions", {"messages": berichten, "temperature": 0, "top_p": 1, "repeat_penalty": 1.05,
                                            "cache_prompt": True, "max_tokens": max_tokens,
                                            "chat_template_kwargs": {"enable_thinking": False}}
    kop = {"Content-Type": "application/json"}
    if os.environ.get("RECIPAI_TAALMODEL_SLEUTEL"):
        kop["Authorization"] = "Bearer " + os.environ["RECIPAI_TAALMODEL_SLEUTEL"]
    req = urllib.request.Request(os.environ["RECIPAI_TAALMODEL_URL"].rstrip("/") + pad,
                                 data=json.dumps(body).encode("utf-8"), headers=kop)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (vast, lokaal adres)
            data = json.loads(r.read())
        tekst = data["content"] if pad == "/completion" else data["choices"][0]["message"]["content"]
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise TaalmodelFout(f"taalmodel: {e}") from e
    if vertaal.antwoorden is not None:
        vertaal.antwoorden.append(tekst)
    return tekst


def _vraag(items, bron, doel, context, timeout):
    beschermd = [bescherm(t) for _, t in items]
    teksten = lees_antwoord(_stel_vraag(items, beschermd, bron, doel, context, timeout), len(items))
    ontbreekt = [i for i, v in enumerate(teksten) if v is None]
    if ontbreekt:
        # Het model sloeg regels over (soms een heel onderdeel, zoals de titel en de ingrediënten): die nog één keer
        # apart vragen, met de titel erbij als die er niet zelf in zit.
        deel = [items[i] for i in ontbreekt]
        titel = context or next((t for s, t in items if s == "titel" and (s, t) not in deel), None)
        try:
            tweede = lees_antwoord(_stel_vraag(deel, [beschermd[i] for i in ontbreekt], bron, doel, titel, timeout), len(deel))
        except TaalmodelFout:
            tweede = [None] * len(deel)
        for i, v in zip(ontbreekt, tweede):
            teksten[i] = v
    uit = []
    for (soort, t), (_, maten), v in zip(items, beschermd, teksten):
        hersteld = herstel(v, maten) if v is not None else None
        goed = controleer(t, hersteld, bron, doel, kaal=v, soort=soort) if hersteld is not None else None
        uit.append(goed)
        if vertaal.ruw is not None:
            vertaal.ruw.append({"soort": soort, "bron": t, "model": v, "uit": goed})
    return uit


def vertaal(items, bron, doel="nl", timeout=900):
    """Vertaal een heel recept. Geeft per item de vertaling terug, of None waar het model faalde.
    Lange recepten gaan in stukken (met de titel erbij als context); lukt één stuk niet, dan houden alleen die
    regels de snelle vertaling. Lukt geen enkel stuk, dan volgt TaalmodelFout."""
    if not beschikbaar():
        raise TaalmodelFout("niet_beschikbaar")
    items = [(s, t) for s, t in items]
    titel = next((t for s, t in items if s == "titel"), None)
    uit, fout, gelukt = [], None, 0
    with _SLOT:
        t0 = time.time()
        for i, stuk in enumerate(stukken(items)):
            context = titel if i and titel and all(s != "titel" for s, _ in stuk) else None
            try:
                uit += _vraag(stuk, bron, doel, context, timeout)
                gelukt += 1
            except TaalmodelFout as e:
                fout = e
                uit += [None] * len(stuk)
    if not gelukt and fout:
        raise fout
    vertaal.laatste = {"duur": time.time() - t0, "goed": sum(v is not None for v in uit), "van": len(items)}
    return uit


vertaal.ruw = None  # zet op een lijst om per regel te zien wat het model gaf (voor het lab)
vertaal.antwoorden = None  # zet op een lijst om de ruwe antwoorden van het model te bewaren (voor het lab)


# ----------------------------------------------------------------------------- installeren (uit de eigen release)
# De installer haalt llama-server en het model uit de release van RecipAI zelf; de SHA-256 van elk onderdeel staat
# vast in taalmodel.json in deze repo. Een onderbroken download gaat verder waar hij was.

MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "taalmodel.json")


def manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)


def arch():
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        return "x64"
    if m in ("aarch64", "arm64"):
        return "arm64"
    return m


def kies(geheugen_mb, kernen, schijf_mb, man=None):
    """Het beste model dat op deze machine past (geheugen, processorkernen, vrije schijfruimte), of None."""
    man = man or manifest()
    if arch() not in man.get("server", {}):
        return None
    for m in man.get("modellen", []):
        if not m.get("auto", True):
            continue  # alleen als je er zelf om vraagt
        if geheugen_mb >= m["min_geheugen_mb"] and kernen >= m.get("min_kernen", 1) and \
                schijf_mb >= m["grootte"] / 1e6 + 1500:
            return m["naam"]
    return None


def _download(url, naar, sha, voortgang=None):
    """Download url naar het open bestand naar (vanaf de huidige plek) en controleer de SHA-256.
    Gaat het mis, dan wordt het bestand teruggezet tot waar het was."""
    begin = naar.tell()
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 (vast adres uit de manifest)
            while True:
                blok = r.read(1 << 20)
                if not blok:
                    break
                h.update(blok)
                naar.write(blok)
                if voortgang:
                    voortgang(len(blok))
        if h.hexdigest() != sha:
            raise TaalmodelFout(f"beschadigd: {url.rsplit('/', 1)[-1]}")
    except (urllib.error.URLError, OSError, TaalmodelFout) as e:
        naar.seek(begin)
        naar.truncate()
        raise TaalmodelFout(f"download mislukt: {e}") from e


def _toon(tekst):
    print(tekst, flush=True)


def haal_server(doelmap, man=None, toon=_toon):
    """llama-server voor deze processor in doelmap/llama (opnieuw alleen als de versie veranderd is)."""
    man = man or manifest()
    info = man["server"].get(arch())
    if not info:
        raise TaalmodelFout(f"geen llama-server voor {arch()}")
    klaar = os.path.join(doelmap, "llama")
    merk = os.path.join(klaar, ".sha256")
    try:
        with open(merk, encoding="utf-8") as f:
            if f.read().strip() == info["sha256"] and os.path.isfile(os.path.join(klaar, "llama-server")):
                return klaar
    except OSError:
        pass
    os.makedirs(doelmap, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=doelmap, suffix=".tar.gz")
    nieuw = os.path.join(doelmap, "llama.nieuw")
    try:
        toon(f"llama-server ({man.get('llama_cpp', '')}, {arch()}) ophalen...")
        with os.fdopen(os.dup(fd), "r+b") as f:
            for poging in range(3):
                try:
                    _download(f"{man['release']}/{info['bestand']}", f, info["sha256"])
                    break
                except TaalmodelFout:
                    if poging == 2:
                        raise
                    time.sleep(3)
        shutil.rmtree(nieuw, ignore_errors=True)
        os.makedirs(nieuw)
        with tarfile.open(tmp) as t:
            for lid in t.getmembers():
                if lid.name.startswith("/") or ".." in lid.name.split("/") or not (lid.isfile() or lid.isdir() or lid.issym()):
                    raise TaalmodelFout("onveilig archief")
                if lid.issym() and (lid.linkname.startswith("/") or ".." in lid.linkname.split("/")):
                    raise TaalmodelFout("onveilig archief")
            if hasattr(tarfile, "data_filter"):
                t.extractall(nieuw, filter="data")
            else:
                t.extractall(nieuw)  # noqa: S202 (gecontroleerd hierboven)
        if not os.path.isfile(os.path.join(nieuw, "llama-server")):
            raise TaalmodelFout("llama-server ontbreekt in het archief")
        for naam_ in os.listdir(nieuw):
            pad = os.path.join(nieuw, naam_)
            if os.path.isfile(pad) and not os.path.islink(pad):
                os.chmod(pad, 0o755 if naam_ == "llama-server" else 0o644)
        os.chmod(nieuw, 0o755)
        with open(os.path.join(nieuw, ".sha256"), "w", encoding="utf-8") as f:
            f.write(info["sha256"])
        oud = os.path.join(doelmap, "llama.oud")
        shutil.rmtree(oud, ignore_errors=True)
        if os.path.exists(klaar):
            os.replace(klaar, oud)
        os.replace(nieuw, klaar)
        shutil.rmtree(oud, ignore_errors=True)
        return klaar
    finally:
        os.close(fd)
        if os.path.exists(tmp):
            os.remove(tmp)
        shutil.rmtree(nieuw, ignore_errors=True)


def model_pad(doelmap, naam_):
    return os.path.join(doelmap, f"{naam_}.gguf")


def model_klaar(doelmap, info):
    pad = model_pad(doelmap, info["naam"])
    try:
        with open(pad + ".sha256", encoding="utf-8") as f:
            return f.read().strip() == info["sha256"] and os.path.getsize(pad) == info["grootte"]
    except OSError:
        return False


def haal_model(naam_, doelmap, man=None, toon=_toon):
    """Het model in doelmap/<naam>.gguf: in stukken uit de release, elk stuk gecontroleerd, daarna het geheel.
    Een onderbroken download gaat verder bij het eerste stuk dat nog ontbreekt. Andere modellen in de map gaan weg."""
    man = man or manifest()
    info = next((m for m in man.get("modellen", []) if m["naam"] == naam_), None)
    if not info:
        raise TaalmodelFout(f"onbekend model: {naam_}")
    os.makedirs(doelmap, exist_ok=True)
    pad = model_pad(doelmap, naam_)
    if not model_klaar(doelmap, info):
        tmp = os.path.join(doelmap, f".{naam_}.gguf.deel")
        bestaand = os.path.getsize(tmp) if os.path.exists(tmp) else 0
        nodig = info["grootte"] - bestaand
        vrij = shutil.disk_usage(doelmap).free
        if vrij < nodig + 300 * 1024 * 1024:
            # Te krap: een ander (ouder) model in deze map gaat er na deze download toch uit, dus eerst dat weg
            # (zo rekent "kies" ook). De dienst die het gebruikte, heeft de installer al stilgezet.
            anderen = [os.path.join(doelmap, n) for n in os.listdir(doelmap)
                       if n.endswith((".gguf", ".gguf.deel")) and not n.startswith((f"{naam_}.gguf", f".{naam_}.gguf"))]
            if anderen and vrij + sum(os.path.getsize(x) for x in anderen) >= nodig + 300 * 1024 * 1024:
                toon("Ruimte maken: het vorige model gaat eerst weg.")
                for x in anderen:
                    for y in (x, x + ".sha256"):
                        try:
                            os.remove(y)
                        except OSError:
                            pass
                vrij = shutil.disk_usage(doelmap).free
        if vrij < nodig + 300 * 1024 * 1024:
            raise TaalmodelFout(f"te weinig schijfruimte in {doelmap}: {nodig / 1e9:.1f} GB nodig, {vrij / 1e9:.1f} GB vrij")
        with open(tmp, "r+b" if bestaand else "w+b") as f:
            # Wat er al staat (van een onderbroken download) stuk voor stuk nalopen; vanaf het eerste foute stuk opnieuw.
            f.seek(0)
            gecontroleerd = 0
            for deel in info["delen"]:
                if gecontroleerd + deel["grootte"] > bestaand:
                    break
                h = hashlib.sha256()
                rest = deel["grootte"]
                while rest:
                    blok = f.read(min(rest, 1 << 20))
                    if not blok:
                        break
                    h.update(blok)
                    rest -= len(blok)
                if rest or h.hexdigest() != deel["sha256"]:
                    break
                gecontroleerd += deel["grootte"]
            f.seek(gecontroleerd)
            f.truncate()
            if gecontroleerd:
                toon(f"Verder met de download ({gecontroleerd / 1e9:.1f} van {info['grootte'] / 1e9:.1f} GB was er al).")
            else:
                toon(f"Taalmodel {naam_} ophalen ({info['grootte'] / 1e9:.1f} GB)...")
            stand = {"n": gecontroleerd, "getoond": -1}

            def voortgang(n):
                stand["n"] += n
                pct = int(stand["n"] * 100 / info["grootte"])
                if pct // 10 != stand["getoond"] // 10 and pct < 100:
                    stand["getoond"] = pct
                    toon(f"  {pct}%")

            basis = info.get("release") or man["release"]  # een model kan in een andere (nieuwere) release staan
            klaar = 0
            for deel in info["delen"]:
                if klaar + deel["grootte"] <= gecontroleerd:
                    klaar += deel["grootte"]
                    continue
                for poging in range(4):
                    try:
                        _download(f"{basis}/{deel['bestand']}", f, deel["sha256"], voortgang=voortgang)
                        break
                    except TaalmodelFout:
                        stand["n"] = f.tell()
                        if poging == 3:
                            raise
                        time.sleep(5 * (poging + 1))
                klaar += deel["grootte"]
            f.flush()
            os.fsync(f.fileno())
        toon("Controleren...")
        h = hashlib.sha256()
        with open(tmp, "rb") as f:
            for blok in iter(lambda: f.read(1 << 22), b""):
                h.update(blok)
        if h.hexdigest() != info["sha256"]:
            os.remove(tmp)
            raise TaalmodelFout("het model klopt niet na de download; probeer het opnieuw")
        os.chmod(tmp, 0o644)
        os.replace(tmp, pad)
        with open(pad + ".sha256", "w", encoding="utf-8") as f:
            f.write(info["sha256"])
        os.chmod(pad + ".sha256", 0o644)
    for naam2 in os.listdir(doelmap):  # andere (oude) modellen opruimen
        if naam2.endswith((".gguf", ".gguf.sha256", ".gguf.deel")) and not naam2.startswith((f"{naam_}.gguf", f".{naam_}.gguf")):
            try:
                os.remove(os.path.join(doelmap, naam2))
            except OSError:
                pass
    return pad
