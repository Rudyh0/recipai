"""Recepten vertalen met de eigen vertaler van RecipAI (vertaler.py): draait helemaal op je eigen server,
zonder diensten van anderen. Uitzetten kan met RECIPAI_TRANSLATE=uit.

Hoeveelheden en eenheden aan het begin van een ingrediënt worden nooit naar de vertaler gestuurd:
"2 cups flour" wordt "2 cups" + "flour" -> "2 cups bloem". Zo blijft omrekenen werken.
"""

import hashlib
import json
import os
import re

from . import taalmodel
from .vertaler import VERTALER, VertaalFout

# ----------------------------------------------------------------------------- taal herkennen

STOPWORDS = {
    "nl": "de het een en van in op met voor is te aan zijn je als bij of uit dan tot ook nog maar naar wordt minuten laat snijd voeg doe pan".split(),
    "en": "the and of to a in with for is on it until into add minutes stir until about over your from cook".split(),
    "de": "der die das und mit in den für ist zu von auf dem ein eine minuten geben bis etwa alles noch".split(),
    "fr": "le la les et de des du un une avec pour dans au en est minutes ajouter jusqu sur faire".split(),
    "es": "el la los las y de del con en para un una por al minutos hasta añadir que se".split(),
    "it": "il la le e di del della con in per un una al minuti fino aggiungere che si".split(),
    "pt": "o a os as e de do da com em para um uma ao minutos até adicione que se".split(),
    "sv": "och med i av en till på som det minuter tills lägg den".split(),
    "da": "og med i af en til på som det minutter indtil kom den".split(),
    "pl": "i z w na do oraz minut aż dodaj się jest".split(),
    "no": "og med i av en til på som det minutter til den ha".split(),
    "fi": "ja on kanssa minuuttia lisää noin kunnes sekoita".split(),
    "hu": "és a az egy hogy meg fel perc kb majd hozzá".split(),
    "cs": "a v na se je do minut přidáme dáme až".split(),
    "sk": "a v na sa je do minút pridáme dáme až".split(),
    "ro": "și cu în de la se minute până adăugați".split(),
    "tr": "ve bir ile için dakika kadar ekleyin olan".split(),
    "id": "dan yang dengan hingga menit masukkan aduk".split(),
}
LANG_NAMES_NL = {"nl": "Nederlands", "en": "Engels", "de": "Duits", "fr": "Frans", "es": "Spaans", "it": "Italiaans",
                 "pt": "Portugees", "sv": "Zweeds", "da": "Deens", "no": "Noors", "nb": "Noors", "pl": "Pools",
                 "hu": "Hongaars", "sk": "Slowaaks", "cs": "Tsjechisch", "ru": "Russisch", "el": "Grieks", "tr": "Turks",
                 "ja": "Japans", "zh": "Chinees", "ko": "Koreaans"}


def detect_lang(recipe, html_lang=""):
    text = " ".join([recipe.get("title", "")]
                    + [i for g in recipe.get("ingredient_groups", []) for i in g["items"]]
                    + [s for g in recipe.get("instruction_groups", []) for s in g["steps"]])[:6000]
    if re.search(r"[぀-ヿ]", text):
        return "ja"
    if re.search(r"[가-힯]", text):
        return "ko"
    if re.search(r"[一-鿿]", text):
        return "zh"
    if len(re.findall(r"[Ѐ-ӿ]", text)) > 20:
        return "ru"
    if len(re.findall(r"[Ͱ-Ͽ]", text)) > 20:
        return "el"
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) >= 15:
        scores = {lang: sum(1 for w in words if w in set(sw)) for lang, sw in STOPWORDS.items()}
        best = max(scores, key=scores.get)
        if scores[best] >= 3:
            ranked = sorted(scores.values(), reverse=True)
            # De HTML-taal is een goede tiebreaker (bijv. nl tegenover en bij korte recepten)
            hl = (html_lang or "").split("-")[0].lower()
            if hl in scores and scores[hl] >= ranked[0] * 0.8:
                return hl
            return best
    return (html_lang or "").split("-")[0].lower()


# ----------------------------------------------------------------------------- maten beschermen

_FRAC = "½⅓⅔¼¾⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞"
_NUM = rf"(?:\d+\s+\d+\s*/\s*\d+|\d+\s*[{_FRAC}]|\d+\s*/\s*\d+|[{_FRAC}]|\d+(?:[.,]\d+)?)"
_UNITS = (
    # Eerst de langere vormen uit andere talen, anders wint "c." (cup) bij "1 c. à soupe"
    r"càs|càc|c\.\s?à\.?\s?s\.?|c\.\s?à\.?\s?c\.?|c\.\s?à\s(?:soupe|café)|cuill[eè]res?\sà\s(?:soupe|café)|colher(?:es)?\sde\s(?:sopa|chá)"
    r"|cups?|c\.|tablespoons?|tbsps?\.?|tbs\.?|tbl\.?|T|Tb|teaspoons?|tsps?\.?|t|fluid ounces?|fl\.? ?oz\.?|pints?|pt\.?|quarts?|qt\.?"
    r"|gallons?|gal\.?|ounces?|oz\.?|pounds?|lbs?\.?|sticks?|inch(?:es)?|in\.|milliliters?|millilitres?|ml\.?|mL|centiliters?|cl\.?"
    r"|deciliters?|dl\.?|liters?|litres?|l\.?|L|ltr\.?|milligrams?|mg\.?|grammes?|grams?|gr\.?|g\.?|kilograms?|kilos?|kg\.?"
    r"|centimeters?|cm\.?|millimeters?|mm\.?|eetlepels?|el\.?|EL|theelepels?|tl\.?|TL|Essl\.?|Teel\.?|kopjes?|bekers?|Tassen?|tasses?|tazas?"
    # Lepels en kopjes in andere talen (de omrekenaar kent ze en toont ze in jouw taal)
    r"|Esslöffel|Teelöffel|cucharadas?|cucharaditas?|cucchia(?:i|io|ini|ino)|xícaras?|tazze|tazza"
    r"|łyż(?:ka|ki|ek)|łyżecz(?:ka|ki|ek)|szklan(?:ka|ki|ek)|ek|evőkanál|kk|kávéskanál|dkg|dag|lžíce|lžička|lžičky|hrnek|hrnky"
)
_PREFIX = re.compile(rf"^\s*((?:ca\.?\s*|about\s+|±\s*)?{_NUM}(?:\s*(?:-|–|to|tot)\s*{_NUM})?(?:\s*(?:{_UNITS})(?=$|[\s,;:)]))?)\s*(.*)$")


def split_prefix(line):
    m = _PREFIX.match(line)
    if not m or not m.group(2):
        return "", line
    return m.group(1).strip(), m.group(2)


# ----------------------------------------------------------------------------- vertalers

VERSIE = 2  # verhogen als de vertaler beter wordt: oude vertalingen in de cache tellen dan niet meer


class TranslateError(Exception):
    pass


def provider():
    """De eigen vertaler, tenzij uitgezet (RECIPAI_TRANSLATE=uit) of niet geïnstalleerd."""
    p = (os.environ.get("RECIPAI_TRANSLATE") or "lokaal").strip().lower()
    if p in ("uit", "off", "nee", "none", "0"):
        return None
    return "lokaal" if VERTALER.beschikbaar() else None


def enabled():
    return provider() is not None


def translate_items(items, target, source=None):
    """items: lijst van (soort, tekst). Soort helpt de vertaler het beste model te kiezen."""
    if not provider():
        raise TranslateError("translate_disabled")
    try:
        res = VERTALER.vertaal(items, source or "mul", target)
    except VertaalFout as e:
        raise TranslateError(f"translate_failed: {e}") from e
    except Exception as e:  # noqa: BLE001
        raise TranslateError(f"translate_failed: {e}") from e
    if len(res) != len(items):
        raise TranslateError("translate_bad_output")
    return res


def beste_beschikbaar():
    """Staat de beste laag (het lokale taalmodel) aan?"""
    return provider() is not None and taalmodel.beschikbaar()


def _laag(kwaliteit):
    if kwaliteit == "beste":
        return f"beste:{taalmodel.naam()}"
    return os.environ.get("RECIPAI_VERTALER_KWALITEIT", "hoog")


def _sleutel(recipe, target, kwaliteit):
    return hashlib.sha256(f"{VERSIE}|{provider()}|{_laag(kwaliteit)}|{target}|".encode()
                          + json.dumps(recipe, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def bewaarde_vertaling(recipe, target, db, kwaliteit=None):
    """Een eerder gemaakte vertaling uit de cache (of None)."""
    if db is None:
        return None
    return db.translation_get(_sleutel(recipe, target, kwaliteit))


def _zelfde_hoofdletter(v, voorbeeld):
    """Een taalmodel begint een ingrediënt graag met een hoofdletter, ook als het achter de hoeveelheid komt
    ("1 lb Magere rundergehakt"). Volg de snelle vertaling, die de bron volgt: begint die klein, dan deze ook.
    Eigennamen ("Parmezaanse kaas") houden zo hun hoofdletter, want die heeft de snelle vertaling dan ook."""
    if v[:1].isupper() and v[1:2].islower() and voorbeeld[:1].islower():
        return v[0].lower() + v[1:]
    return v


def translate_recipe(recipe, target, db=None, kwaliteit=None):
    """Vertaal een recept. Geeft een nieuw recept terug met translated_from en lang.
    kwaliteit="beste": eerst de snelle vertaler, daarna het lokale taalmodel over het hele recept met context;
    regels waar het taalmodel niet door de controle komt, houden de snelle vertaling."""
    beste = kwaliteit == "beste"
    if beste and not beste_beschikbaar():
        raise TranslateError("translate_disabled")
    source = recipe.get("lang") or detect_lang(recipe)
    key = _sleutel(recipe, target, kwaliteit)
    if db is not None:
        cached = db.translation_get(key)
        if cached:
            return cached

    items = []

    def want(soort, s):
        if s and re.search(r"[^\W\d_]", s):
            items.append((soort, s))

    want("titel", recipe.get("title", ""))
    for k in ("description", "notes"):
        want("tekst", recipe.get(k, ""))
    want("kop", recipe.get("yield_text", ""))
    for g in recipe.get("ingredient_groups", []):
        want("kop", g.get("name", ""))
        for item in g["items"]:
            pre, rest = split_prefix(item)
            want("ingr", rest)
    for g in recipe.get("instruction_groups", []):
        want("kop", g.get("name", ""))
        for st in g["steps"]:
            want("stap", st)

    uniq = list(dict.fromkeys(items))
    done = dict(zip(uniq, translate_items(uniq, target, source or None)))
    if beste and uniq:
        try:
            verfijnd = taalmodel.vertaal(uniq, source or "", target)
        except taalmodel.TaalmodelFout as e:
            raise TranslateError(f"translate_failed: {e}") from e
        for item, v in zip(uniq, verfijnd):
            if v:
                done[item] = _zelfde_hoofdletter(v, done.get(item) or item[1]) if item[0] == "ingr" else v

    def tr(soort, s):
        return done.get((soort, s), s) if s else s

    out = dict(recipe)
    out["title"] = tr("titel", recipe.get("title", ""))
    for k in ("description", "notes"):
        out[k] = tr("tekst", recipe.get(k, ""))
    out["yield_text"] = tr("kop", recipe.get("yield_text", ""))
    out["ingredient_groups"] = []
    for g in recipe.get("ingredient_groups", []):
        regels = []
        for item in g["items"]:
            pre, rest = split_prefix(item)
            regels.append(f"{pre} {tr('ingr', rest)}".strip() if pre else tr("ingr", item))
        out["ingredient_groups"].append({"name": tr("kop", g.get("name", "")), "items": regels})
    out["instruction_groups"] = [{"name": tr("kop", g.get("name", "")), "steps": [tr("stap", st) for st in g["steps"]]}
                                 for g in recipe.get("instruction_groups", [])]
    out["lang"] = target
    out["translated_from"] = source or ""
    if db is not None:
        db.translation_put(key, out)
    return out
