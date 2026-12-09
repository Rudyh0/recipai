"""De eigen vertaler van RecipAI.

Draait helemaal op je eigen server: neurale vertaalmodellen (OPUS-MT van de Universiteit van Helsinki,
licentie CC-BY 4.0, omgezet naar CTranslate2) plus een eigen keukenwoordenlijst (keukentaal.py).
Er gaat geen tekst naar een andere partij en er is geen account of sleutel nodig.

Hoe een recept vertaald wordt:
  - per soort tekst het model dat daar het best in is (getest op echte recepten):
      ingrediënten: basismodel, met het woord "Ingredient:" ervoor als context
      bereiding, titel, tips: het grote model (vloeiender), met het basismodel als vangnet
  - talen zonder goed rechtstreeks model gaan via het Engels (bijv. Spaans -> Engels -> Nederlands)
  - hoeveelheden aan het begin van een ingrediënt gaan nooit door het model
  - dubbelzinnige maten in de bereiding (oz, lb, °F, ...) worden beschermd
  - vaste keukentermen komen uit de woordenlijst

Modellen staan in RECIPAI_MODELLEN (standaard /var/lib/recipai/modellen). Ontbreekt er een, dan haalt
RecipAI hem één keer op uit de release van RecipAI op GitHub (RECIPAI_MODELLEN_URL).
"""

import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import unicodedata
import urllib.request
from collections import OrderedDict

from . import keukentaal

THREADS = int(os.environ.get("RECIPAI_VERTALER_THREADS", "0") or 0) or min(4, os.cpu_count() or 2)
MAX_GELADEN = int(os.environ.get("RECIPAI_VERTALER_MAX", "4"))

# Welk model brengt een taal naar het Engels (getest; zie lab/). Andere talen: mul-en.
NAAR_EN = {
    "de": "de-en", "fr": "fr-en", "es": "es-en", "it": "it-en", "pt": "roa-en", "ro": "roa-en", "ca": "ca-en",
    "gl": "gl-en", "nl": "nl-en", "sv": "sv-en", "da": "da-en", "no": "gmq-en-big", "nb": "gmq-en-big", "nn": "gmq-en-big",
    "is": "is-en", "fi": "fi-en", "et": "et-en", "lv": "lv-en", "lt": "lt-en-big", "pl": "pl-en", "cs": "cs-en",
    "sk": "sk-en", "hu": "hu-en-big", "ru": "zle-en-big", "uk": "uk-en", "be": "zle-en-big", "bg": "bg-en", "hr": "zls-en",
    "sr": "zls-en", "bs": "zls-en", "sl": "zls-en", "mk": "zls-en", "el": "grk-en", "tr": "tr-en-big", "ja": "ja-en",
    "zh": "zh-en", "ko": "ko-en", "ar": "ar-en", "he": "he-en-big", "id": "id-en", "ms": "id-en", "vi": "vi-en",
    "th": "th-en",
}
# Niet gebruiken: deze grote modellen bleken bij het omzetten kapot te gaan (geven onzin).
KAPOT = {"it-en-big", "el-en-big", "ces_slk-en-big"}

# Wat de installer meteen ophaalt; de rest komt vanzelf zodra een recept in die taal langskomt.
KERN = ["en-nl", "gmw-gmw-big", "de-en", "fr-en", "es-en", "it-en", "mul-en"]
ALLEEN_HOOG = {"gmw-gmw-big"}
# Rechtstreekse routes die beter bleken dan via het Engels
DIRECT = {
    ("nl", "en"): {"*": [("nl-en", "")]},
}
# Getest en afgewezen: de-nl en es-nl rechtstreeks (via het Engels is duidelijk beter).
# Engels -> Nederlands per soort tekst. "snel" gebruikt alleen het basismodel (minder geheugen, sneller).
EN_NL = {
    "hoog": {"ingr": [("en-nl", "")], "kop": [("en-nl", "")], "*": [("gmw-gmw-big", ">>nld<<")]},
    "snel": {"*": [("en-nl", "")]},
}
TERUGVAL = {"gmw-gmw-big": ("en-nl", "")}  # vangnet als het grote model Engelse woorden laat staan

# "Ingredient:" ervoor geeft het model context (anders wordt "turkey" bijvoorbeeld "Turkije")
DRAGER = {"en": "Ingredient: ", "de": "Zutat: ", "fr": "Ingrédient : ", "es": "Ingrediente: ", "it": "Ingrediente: ",
          "pt": "Ingrediente: ", "nl": "Ingrediënt: ", "pl": "Składnik: ", "sv": "Ingrediens: ", "da": "Ingrediens: ",
          "no": "Ingrediens: ", "nb": "Ingrediens: ", "hu": "Hozzávaló: ", "cs": "Surovina: ", "sk": "Surovina: ",
          "ru": "Ингредиент: ", "uk": "Інгредієнт: ", "fi": "Ainesosa: ", "tr": "Malzeme: ", "el": "Υλικό: ", "ro": "Ingredient: "}
_DRAGER_WEG = re.compile(r"^\s*[\"'“]?(?:(?:Ingredi[eë]nt(?:en)?|Ingredients?|Ingrediente|Zutat(?:en)?|Ingrédients?|Składnik|Ingrediens"
                         r"|(?:Raw )?Materials?|Grondstof(?:fen)?|Bestanddeel|Onderdeel|Component|Hozzávaló|Surovina|Malzeme)\s*[:：]\s*"
                         r"|(?:Ingredi[eë]nt(?:en)?|Ingredients?)\s+)", re.I)
_MEERVOUD = re.compile(r"(\w)\((n|en|e|er|s|es|eren)\)")


def kwaliteit():
    return "snel" if os.environ.get("RECIPAI_VERTALER_KWALITEIT", "hoog") == "snel" else "hoog"


def plan(bron, doel, soort):
    """Lijst van (model, token)-stappen voor deze taal en soort tekst, of None."""
    if bron == doel:
        return []
    if (bron, doel) in DIRECT:
        d = DIRECT[(bron, doel)]
        return list(d.get(soort, d["*"]))
    if doel == "en":
        return [(NAAR_EN.get(bron, "mul-en"), "")]
    if doel == "nl":
        tabel = EN_NL[kwaliteit()]
        en_nl = list(tabel.get(soort, tabel["*"]))
        if bron == "en":
            return en_nl
        return [(NAAR_EN.get(bron, "mul-en"), "")] + en_nl
    return None


class VertaalFout(Exception):
    pass


# ----------------------------------------------------------------------------- zinnen knippen

_AFK = (r"(?:ca|approx|appr|e\.g|i\.e|min|max|tbsp|tsp|tbs|oz|lb|lbs|pt|qt|gr|kg|ml|cl|dl|no|nr|st|dr|vs|etc|incl|excl|bzw"
        r"|ggf|evtl|z\.b|u\.a|el|tl|env|cf|p\.ex|ecc|aprox|th|vel|q\.b|mins?|hrs?|sec|temp|pkg|tbl)")
_ZIN = re.compile(r"(?<=[.!?。！？])\s+(?=[\"'“‘(\[]?[A-ZÀ-ÖØ-ÞĀ-ſА-ЯΑ-Ω0-9])")


def zinnen(tekst):
    """Knip een tekst in zinnen (niet na afkortingen zoals 'ca.' of 'tbsp.')."""
    tekst = tekst.strip()
    delen, start = [], 0
    for m in _ZIN.finditer(tekst):
        voor = tekst[start:m.start()]
        if re.search(rf"\b{_AFK}\.$", voor, re.I) or re.search(r"\b[A-Z]\.$", voor):
            continue
        delen.append(tekst[start:m.start()].strip())
        start = m.end()
    delen.append(tekst[start:].strip())
    return [d for d in delen if d]


# ----------------------------------------------------------------------------- een model

def _lees_json(pad):
    with open(pad, encoding="utf-8") as f:
        return json.load(f)


def model_map():
    return os.environ.get("RECIPAI_MODELLEN") or "/var/lib/recipai/modellen"


class Model:
    def __init__(self, pad, meta):
        self.pad = pad
        self.meta = meta
        self.naam = os.path.basename(pad)
        self._tr = None
        self._sp = None
        self._tekens = None
        self.lock = threading.Lock()

    def laad(self):
        with self.lock:
            if self._tr is None:
                import ctranslate2
                import sentencepiece as spm
                self._tr = ctranslate2.Translator(self.pad, device="cpu", compute_type="int8",
                                                  inter_threads=1, intra_threads=THREADS)
                self._sp = (spm.SentencePieceProcessor(model_file=os.path.join(self.pad, "source.spm")),
                            spm.SentencePieceProcessor(model_file=os.path.join(self.pad, "target.spm")))
                sp = self._sp[0]
                self._tekens = set("".join(sp.id_to_piece(i) for i in range(sp.get_piece_size())))
            return self._tr, self._sp

    def los(self):
        with self.lock:
            self._tr = self._sp = self._tekens = None

    def _bekend(self, tekst):
        """Tekens die het model niet kent (bijv. î in crème fraîche) vereenvoudigen, anders krijg je '⁇'."""
        uit = []
        for ch in tekst:
            if ch in self._tekens or ch.isspace() or ch.isdigit():
                uit.append(ch)
                continue
            basis = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
            uit.append(basis if basis and all(c in self._tekens for c in basis) else ch)
        return "".join(uit)

    def vertaal(self, zinnen_, token=""):
        tr, (sp_s, sp_t) = self.laad()
        toks = [([token] if token else []) + sp_s.encode(self._bekend(z), out_type=str)[:400] + ["</s>"] for z in zinnen_]
        lengte = max((len(t) for t in toks), default=10)
        res = tr.translate_batch(toks, beam_size=4, max_batch_size=24, max_decoding_length=min(512, int(lengte * 2.2) + 12),
                                 repetition_penalty=1.05, no_repeat_ngram_size=4)
        return [_herstel_onbekend(sp_t.decode(r.hypotheses[0])) for r in res]


def _zinsletters(tekst):
    """Engelse titels staan vaak In Hoofdletters Per Woord; een vertaalmodel houdt zulke woorden dan voor een naam
    en laat ze staan ("Best Chocolate Chip Cookies"). Daarom eerst naar gewone zinsletters (afkortingen als BBQ blijven)."""
    woorden = tekst.split()
    lang = [w for w in woorden if re.match(r"[^\W\d_]{3,}", w)]
    if len(lang) < 2 or sum(1 for w in lang if w[0].isupper()) < 0.6 * len(lang):
        return tekst
    uit = [w if k == 0 or not (w[:1].isupper() and w[1:].islower()) else w.lower() for k, w in enumerate(woorden)]
    return " ".join(uit)


# Het doelvocabulaire van sommige modellen mist é/è/ñ...: "sauté" komt dan terug als "saut ⁇". Bekende woorden herstellen.
_GEACCENTUEERD = """sauté sautéed sautéing sautés crème purée puréed café soufflé flambé flambéed rosé entrée frappé consommé glacé
fraîche crêpe crêpes pâté jalapeño jalapeños piña brûlée gruyère béchamel mélange entrecôte açaí naïve""".split()
_ONBEKEND_RX = [(re.compile("".join((r"\s?⁇" if i == len(w) - 1 else r"\s?⁇\s?") if ord(c) > 127 else re.escape(c)
                                    for i, c in enumerate(w)) + r"(?!\w)", re.I), w)
                for w in sorted(_GEACCENTUEERD, key=len, reverse=True)]


def _herstel_onbekend(tekst):
    if "⁇" in tekst:
        for rx, woord in _ONBEKEND_RX:
            tekst = rx.sub(lambda m: woord[:1].upper() + woord[1:] if m.group(0)[:1].isupper() else woord, tekst)
        tekst = re.sub(r"\s*⁇\s*", " ", tekst)
    return re.sub(r"\s{2,}", " ", tekst).strip()


# ----------------------------------------------------------------------------- de vertaler

class Vertaler:
    def __init__(self):
        self.lock = threading.Lock()
        self.modellen = {}
        self.geladen = OrderedDict()
        self.scan_tijd = 0
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()
        self.download_lock = threading.Lock()

    def scan(self, force=False):
        if not force and time.time() - self.scan_tijd < 60:
            return
        gevonden = {}
        d = model_map()
        if os.path.isdir(d):
            for naam in os.listdir(d):
                pad = os.path.join(d, naam)
                meta_p = os.path.join(pad, "recipai.json")
                if os.path.isfile(meta_p) and os.path.isfile(os.path.join(pad, "model.bin")):
                    try:
                        gevonden[naam] = self.modellen.get(naam) or Model(pad, _lees_json(meta_p))
                    except (OSError, ValueError):
                        continue
        with self.lock:
            self.modellen = gevonden
            self.scan_tijd = time.time()

    @staticmethod
    def runtime_ok():
        try:
            import ctranslate2  # noqa: F401
            import sentencepiece  # noqa: F401
            return True
        except ImportError:
            return False

    def beschikbaar(self):
        if not self.runtime_ok():
            return False
        self.scan()
        return bool(self.modellen) or (os.environ.get("RECIPAI_MODELLEN_DOWNLOAD", "1") != "0" and bool(_manifest_url()))

    def bestaat(self, naam):
        self.scan()
        if naam in self.modellen:
            return True
        if os.environ.get("RECIPAI_MODELLEN_DOWNLOAD", "1") == "0":
            return False
        return any(m["naam"] == naam for m in (_manifest() or {}).get("modellen", []))

    def model(self, naam):
        self.scan()
        if naam not in self.modellen:
            if os.environ.get("RECIPAI_MODELLEN_DOWNLOAD", "1") == "0":
                raise VertaalFout(f"model_ontbreekt:{naam}")
            download_model(naam)
            self.scan(force=True)
        m = self.modellen.get(naam)
        if m is None:
            raise VertaalFout(f"model_ontbreekt:{naam}")
        with self.lock:
            self.geladen[naam] = m
            self.geladen.move_to_end(naam)
            while len(self.geladen) > MAX_GELADEN:
                _, oud = self.geladen.popitem(last=False)
                oud.los()
        return m

    # -------------------------------------------------------------- cache

    def _cget(self, k):
        with self.cache_lock:
            if k in self.cache:
                self.cache.move_to_end(k)
                return self.cache[k]
        return None

    def _cput(self, k, v):
        with self.cache_lock:
            self.cache[k] = v
            while len(self.cache) > 50000:
                self.cache.popitem(last=False)

    # -------------------------------------------------------------- vertalen

    def _met_model(self, teksten, naam, token, bron, doel, soort):
        """Een lijst teksten met één model vertalen: zinnen knippen, maten beschermen, achteraf herstellen."""
        m = self.model(naam)
        stukken, waar = [], []
        for j, t in enumerate(teksten):
            for z in zinnen(t) if soort != "ingr" else [t]:
                voor, bescherm = keukentaal.voorbewerk(z, bron, doel)
                stukken.append(voor)
                waar.append((j, bescherm, z))
        vert = m.vertaal(stukken, token) if stukken else []
        per = [[] for _ in teksten]
        opnieuw = []
        tweede = doel == "nl" and naam in TERUGVAL
        mislukt = []
        for n, ((j, bescherm, origineel), v) in enumerate(zip(waar, vert)):
            try:
                per[j].append((origineel, keukentaal.nabewerk(v, bescherm, origineel, bron, doel)))
            except keukentaal.CodeKwijt:
                per[j].append((origineel, None))
                opnieuw.append((j, len(per[j]) - 1, origineel))
            except keukentaal.Mislukt:
                per[j].append((origineel, None))
                mislukt.append((j, len(per[j]) - 1, origineel))
        if opnieuw and not tweede:
            # Een beschermcode sneuvelde (zeldzaam): die zinnen opnieuw, alleen met de maten beschermd
            los = [keukentaal.voorbewerk(o, bron, doel, termen=False) for _, _, o in opnieuw]
            vert2 = m.vertaal([t for t, _ in los], token)
            for (j, k, o), (t, b), v in zip(opnieuw, los, vert2):
                try:
                    per[j][k] = (o, keukentaal.nabewerk(v, b, o, bron, doel))
                except keukentaal.CodeKwijt:
                    try:
                        per[j][k] = (o, keukentaal.nabewerk(m.vertaal([o], token)[0], [], o, bron, doel))
                    except keukentaal.Mislukt:
                        mislukt.append((j, k, o))
                except keukentaal.Mislukt:
                    mislukt.append((j, k, o))
        # Ontspoorde zin naar het Engels? Nog een kans met het algemene meertalige model.
        if mislukt and doel == "en" and naam != "mul-en" and self.bestaat("mul-en"):
            for (j, k, o), v in zip(mislukt, self.model("mul-en").vertaal([o for _, _, o in mislukt])):
                try:
                    per[j][k] = (o, keukentaal.nabewerk(v, [], o, bron, doel))
                except (keukentaal.Mislukt, keukentaal.CodeKwijt):
                    pass
        # Tweede mening: elke zin ook met het basismodel, en per zin de beste kiezen (keukentermen goed, geen Engels).
        if doel == "nl" and naam in TERUGVAL:
            alt_naam, alt_tok = TERUGVAL[naam]
            plekken = [(j, k) for j, zz in enumerate(per) for k in range(len(zz))]
            alt = self._met_model([per[j][k][0] for j, k in plekken], alt_naam, alt_tok, bron, doel, "stap_alt")
            for (j, k), a in zip(plekken, alt):
                o, v = per[j][k]
                kandidaten = [c for c in (v, a) if c is not None]
                per[j][k] = (o, keukentaal.kies(o, kandidaten) if kandidaten else None)
        # Lukte een zin echt niet (onzin of een ongepast woord)? Dan krijgt die tekst None: de aanroeper houdt het origineel.
        return [None if any(v is None for _, v in zz) else " ".join(v for _, v in zz).strip() for zz in per]

    def vertaal(self, items, bron, doel):
        """items: lijst van (soort, tekst) met soort in titel/ingr/stap/kop/tekst. Geeft vertalingen terug."""
        items = list(items)
        uit = [None] * len(items)
        groepen = {}
        for i, (soort, tekst) in enumerate(items):
            if not tekst or not re.search(r"[^\W\d_]", tekst):
                uit[i] = tekst
                continue
            sleutel = f"{bron}|{doel}|{kwaliteit()}|{soort}|{tekst}"
            c = self._cget(sleutel)
            if c is not None:
                uit[i] = c
                continue
            if soort in ("titel", "kop") and bron == "en":
                tekst = _zinsletters(tekst)
                items[i] = (soort, tekst)
            vast = keukentaal.vaste_vertaling(tekst, bron, doel) if soort in ("ingr", "kop", "titel") else None
            if vast is not None:
                uit[i] = vast
                self._cput(sleutel, vast)
                continue
            groepen.setdefault(soort, []).append(i)
        for soort, idx in groepen.items():
            stappen = plan(bron, doel, soort)
            if stappen is None:
                raise VertaalFout(f"geen_route:{bron}-{doel}")
            # Ontbreekt een model voor deze taal (niet hier, niet in de release)? Dan het algemene model naar het Engels.
            stappen = [(n if self.bestaat(n) or not n.endswith(("-en", "-en-big")) else "mul-en", t) for n, t in stappen]
            teksten = [_MEERVOUD.sub(r"\1\2", items[i][1]) for i in idx]  # "Zwiebel(n)" -> "Zwiebeln", "egg(s)" -> "eggs"
            if soort == "ingr":
                teksten = [DRAGER.get(bron, "") + keukentaal.verpakking(t, bron) for t in teksten]
            taal = bron
            for naam, token in stappen:
                stap_doel = "en" if naam.endswith("-en") or naam.endswith("-en-big") else doel
                actief = [k for k, t in enumerate(teksten) if t is not None]
                for k, t in zip(actief, self._met_model([teksten[k] for k in actief], naam, token, taal, stap_doel, soort)):
                    teksten[k] = t
                taal = stap_doel
            for i, t in zip(idx, teksten):
                if t is None:
                    # Liever het origineel dan een ontspoorde of ongepaste vertaling
                    uit[i] = items[i][1]
                    continue
                if soort == "ingr":
                    t = _DRAGER_WEG.sub("", t)
                    if doel == "nl":
                        t = re.sub(r"^(?:de|het|een)\s+(?=\w)", "", t)  # "350 g de courgette" -> "350 g courgette"
                    t = t[:1].lower() + t[1:] if items[i][1][:1].islower() else t
                uit[i] = t
                self._cput(f"{bron}|{doel}|{kwaliteit()}|{soort}|{items[i][1]}", t)
        return uit


# ----------------------------------------------------------------------------- downloaden uit de release

def _manifest_url():
    return os.environ.get("RECIPAI_MODELLEN_URL", "https://github.com/Rudyh0/recipai/releases/download/vertaalmodellen-v1")


_MANIFEST = {"t": 0, "data": None}


def _manifest():
    """Lijst van modellen in de release (een dag lokaal bewaard). Lukt ophalen niet, dan 5 minuten niet opnieuw proberen."""
    nu = time.time()
    if _MANIFEST["t"] and nu - _MANIFEST["t"] < (3600 if _MANIFEST["data"] is not None else 300):
        return _MANIFEST["data"]
    lokaal = os.path.join(model_map(), "manifest.json")
    data = None
    if os.path.exists(lokaal) and nu - os.path.getmtime(lokaal) < 86400:
        try:
            data = _lees_json(lokaal)
        except (OSError, ValueError):
            data = None
    if data is None and _manifest_url():
        try:
            with urllib.request.urlopen(_manifest_url() + "/manifest.json", timeout=20) as r:  # noqa: S310 (vast adres)
                data = json.loads(r.read().decode("utf-8"))
            os.makedirs(model_map(), exist_ok=True)
            with open(lokaal, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except (OSError, ValueError):
            try:
                data = _lees_json(lokaal) if os.path.exists(lokaal) else None
            except (OSError, ValueError):
                data = None
    _MANIFEST.update(t=nu, data=data)
    return data


def download_model(naam):
    man = _manifest() or {}
    info = next((m for m in man.get("modellen", []) if m["naam"] == naam), None)
    if not info:
        raise VertaalFout(f"onbekend_model:{naam}")
    doel = os.path.join(model_map(), naam)
    with VERTALER.download_lock:
        if os.path.isfile(os.path.join(doel, "model.bin")):
            return
        os.makedirs(model_map(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=model_map(), suffix=".tar.gz")
        os.close(fd)
        uitpak = None
        try:
            h = hashlib.sha256()
            with urllib.request.urlopen(f"{_manifest_url()}/{info['bestand']}", timeout=60) as r, open(tmp, "wb") as f:  # noqa: S310
                while True:
                    blok = r.read(1 << 20)
                    if not blok:
                        break
                    h.update(blok)
                    f.write(blok)
            if h.hexdigest() != info["sha256"]:
                raise VertaalFout("download_beschadigd")
            uitpak = tempfile.mkdtemp(dir=model_map())
            with tarfile.open(tmp) as t:
                for lid in t.getmembers():
                    if lid.name.startswith("/") or ".." in lid.name or not (lid.isfile() or lid.isdir()):
                        raise VertaalFout("download_onveilig")
                if hasattr(tarfile, "data_filter"):
                    t.extractall(uitpak, filter="data")
                else:
                    t.extractall(uitpak)  # noqa: S202 (gecontroleerd hierboven)
            shutil.rmtree(doel, ignore_errors=True)
            os.replace(os.path.join(uitpak, naam), doel)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
            if uitpak:
                shutil.rmtree(uitpak, ignore_errors=True)


VERTALER = Vertaler()
