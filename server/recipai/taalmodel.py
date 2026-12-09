"""De beste laag van de eigen vertaler: een lokaal taalmodel (llama.cpp, op deze server) dat het hele recept in één keer
vertaalt, met de context erbij. Zo wordt "skinless chicken" "kip zonder vel" en "shape into cylinders" "vorm er
langwerpige rolletjes van", in plaats van woord-voor-woord.

Het model draait als eigen dienst (llama-server) op 127.0.0.1; adres in RECIPAI_TAALMODEL_URL. Alles blijft op de
server: geen diensten van anderen. Wat het model teruggeeft wordt per regel gecontroleerd (getallen, lengte,
herhalingen, achtergebleven brontaal); een regel die niet door de controle komt, krijgt de snelle vertaling.
"""
import json
import os
import re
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
    "losgeklopt ei; 'ground beef' = rundergehakt; 'pat dry' = droogdeppen; 'deglaze' = afblussen; 'sear' = "
    "aanbraden/dichtschroeien; 'fold in' = voorzichtig erdoor spatelen; 'shape into logs/cylinders' = vorm er "
    "langwerpige rolletjes van; 'crusty bread' = knapperig brood; 'heavy cream' = slagroom; 'all-purpose flour' = "
    "bloem; 'zest' = rasp (de schil); 'simmer' = zachtjes laten koken; 'Bräter' = braadpan; 'papier sulfurisé' = "
    "bakpapier; 'pâte feuilletée' = bladerdeeg; 'porcini' = eekhoorntjesbrood.\n"
    "2. Getallen, hoeveelheden, eenheden, maten en temperaturen blijven precies zoals ze zijn: reken niets om "
    "(400°F blijft 400°F, 9x13-inch blijft 9x13-inch, 1 lb blijft 1 lb). Bedenk geen hoeveelheden die er niet staan.\n"
    "3. Elke regel begint met een nummer tussen vierkante haken. Geef precies dezelfde regels terug, met hetzelfde "
    "nummer en alleen de vertaling erachter. Voeg niets toe, laat niets weg en voeg geen uitleg toe.\n"
    "4. Ingrediënten kort en zonder lidwoord (bijv. 'grote eieren, losgeklopt'). Stappen in de gebiedende wijs "
    "('Verwarm de oven voor op ...'). Kopjes kort ('Voor de saus').\n"
    "5. Eigennamen van gerechten mag je laten staan als er geen gangbare Nederlandse naam is (bijv. soutzoukakia)."
)

_KOPPEN = {"titel": "TITEL", "tekst": "BESCHRIJVING", "ingr": "INGREDIËNTEN", "kop": None, "stap": "BEREIDING"}


def maak_vraag(items, bron, doel="nl"):
    """items: lijst van (soort, tekst). Geeft de gebruikersvraag met genummerde regels, per onderdeel gegroepeerd."""
    regels, vorige = [], None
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
    return f"Vertaal dit recept uit het {taal} naar {doeltaal}. Geef alleen de genummerde regels terug.\n" + "\n".join(regels)


def lees_antwoord(tekst, n):
    """Haal de vertaalde regels uit het antwoord. Geeft een lijst van n teksten (None als een regel ontbreekt)."""
    tekst = re.sub(r"(?s)<think>.*?</think>", "", tekst or "")
    uit = [None] * n
    for ln in tekst.splitlines():
        m = re.match(r"^\s*(?:[-*]\s*)?\[(\d{1,3})\]\s*(.*\S)\s*$", ln)
        if m and 1 <= int(m.group(1)) <= n and uit[int(m.group(1)) - 1] is None:
            uit[int(m.group(1)) - 1] = m.group(2).strip().strip("*").strip()
    return uit


# ----------------------------------------------------------------------------- controle per regel

_BREUKEN = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_GETAL = re.compile(r"\d+(?:[.,]\d+)?(?:/\d+)?")


def _getallen(t):
    for k, v in _BREUKEN.items():
        t = t.replace(k, " " + v)
    return sorted(x.replace(",", ".") for x in _GETAL.findall(t))


def controleer(bron, uit, brontaal, doel="nl"):
    """Is deze vertaalde regel bruikbaar? Geeft de (opgeschoonde) regel terug of None."""
    if not uit:
        return None
    uit = uit.strip().strip('"').strip()
    if not uit or uit.startswith("[") or len(uit) > 3 * len(bron) + 40:
        return None
    if _getallen(bron) != _getallen(uit):
        return None  # een getal veranderd, verdwenen of verzonnen (bijv. °F omgerekend): niet vertrouwen
    if re.search(r"(\b\w+\b)(?:\W+\1\b){3,}", uit) or (len(bron) > 25 and len(uit) < 0.35 * len(bron)):
        return None  # herhaling of een stuk kwijt
    if brontaal != doel and len(bron) > 12 and uit.strip().lower() == bron.strip().lower():
        return None  # niet vertaald
    if doel == "nl" and brontaal == "en" and keukentaal.engels_over(uit) >= 2:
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


_SLOT = threading.Lock()  # één recept tegelijk: het model gebruikt alle processorkernen al


def vertaal(items, bron, doel="nl", timeout=900):
    """Vertaal een heel recept. Geeft per item de vertaling terug, of None waar het model faalde."""
    if not beschikbaar():
        raise TaalmodelFout("niet_beschikbaar")
    items = [(s, t) for s, t in items]
    berichten = [{"role": "system", "content": SYSTEEM}, {"role": "user", "content": maak_vraag(items, bron, doel)}]
    body = {"messages": berichten, "temperature": 0, "top_p": 1, "repeat_penalty": 1.05, "cache_prompt": True,
            "max_tokens": min(4096, 64 + 3 * sum(len(t) for _, t in items) // 2),
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(os.environ["RECIPAI_TAALMODEL_URL"].rstrip("/") + "/v1/chat/completions",
                                 data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with _SLOT:
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (vast, lokaal adres)
                data = json.loads(r.read())
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TaalmodelFout(f"taalmodel: {e}") from e
    tekst = data["choices"][0]["message"]["content"]
    ruw = lees_antwoord(tekst, len(items))
    uit = [controleer(t, v, bron, doel) if v is not None else None for (_, t), v in zip(items, ruw)]
    vertaal.laatste = {"duur": time.time() - t0, "goed": sum(v is not None for v in uit), "van": len(items)}
    return uit
