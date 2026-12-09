"""De eigen vertaler van RecipAI.

Draait helemaal op je eigen server: neurale vertaalmodellen (OPUS-MT van de Universiteit van Helsinki,
licentie CC-BY 4.0, omgezet naar CTranslate2) plus een eigen keukenwoordenlijst. Er gaat geen tekst naar
een andere partij en er is geen account of sleutel nodig.

Modellen staan in RECIPAI_MODELLEN (standaard /var/lib/recipai/modellen), één map per model met
model.bin, source.spm, target.spm en recipai.json. Ontbreekt een model, dan haalt RecipAI het (als dat mag)
één keer op uit de release van RecipAI op GitHub (RECIPAI_MODELLEN_URL).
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
import urllib.request
from collections import OrderedDict

from . import keukentaal

# Welke talen vallen onder de taalgroepen van de modellen
GROEPEN = {
    "gmw": "en de nl af fy lb li yi nds".split(),
    "gem": "en de nl af fy lb da no nb nn sv is fo".split(),
    "gmq": "da no nb nn sv is fo".split(),
    "roa": "fr es it pt ro ca gl oc".split(),
    "ROMANCE": "fr es it pt ro ca gl oc".split(),
    "itc": "fr es it pt ro ca gl la".split(),
    "zle": "ru uk be".split(),
    "zlw": "pl cs sk".split(),
    "zls": "bg hr sr sl mk bs".split(),
    "sla": "ru uk be pl cs sk bg hr sr sl mk bs".split(),
    "ces_slk": "cs sk".split(),
    "fiu": "fi hu et".split(),
    "urj": "fi hu et".split(),
    "grk": ["el"],
    "sem": "ar he mt".split(),
    "trk": "tr az kk uz".split(),
}
DRIELETTER = {"nld": "nl", "eng": "en", "deu": "de", "afr": "af", "fry": "fy", "ltz": "lb", "fra": "fr", "spa": "es",
              "ita": "it", "por": "pt"}

MAX_GELADEN = int(os.environ.get("RECIPAI_VERTALER_MAX", "3"))
THREADS = int(os.environ.get("RECIPAI_VERTALER_THREADS", "0")) or min(4, os.cpu_count() or 2)


class VertaalFout(Exception):
    pass


def _cache_lru(maxsize):
    data = OrderedDict()
    lock = threading.Lock()

    def get(k):
        with lock:
            if k in data:
                data.move_to_end(k)
                return data[k]
        return None

    def put(k, v):
        with lock:
            data[k] = v
            data.move_to_end(k)
            while len(data) > maxsize:
                data.popitem(last=False)
    return get, put


# ----------------------------------------------------------------------------- zinnen knippen

_AFK = r"(?:ca|approx|appr|e\.g|i\.e|min|max|tbsp|tsp|tbs|oz|lb|lbs|pt|qt|gr|kg|ml|cl|dl|no|nr|st|dr|vs|etc|incl|excl|bzw|ggf|evtl|ca|z\.b|u\.a|el|tl|gr|env|cf|p\.ex|ecc|aprox|pág)"
_ZIN = re.compile(r"(?<=[.!?。！？])\s+(?=[\"'“‘(\[]?[A-ZÀ-ÖØ-ÞĀ-ſА-ЯΑ-Ω0-9])")


def zinnen(tekst):
    """Knip een tekst in zinnen (niet na afkortingen zoals 'ca.' of 'tbsp.')."""
    tekst = tekst.strip()
    if len(tekst) < 80:
        return [tekst]
    delen = []
    start = 0
    for m in _ZIN.finditer(tekst):
        voor = tekst[start:m.start()]
        if re.search(rf"\b{_AFK}\.$", voor, re.I) or re.search(r"\b[A-Z]\.$", voor):
            continue
        delen.append(tekst[start:m.start()].strip())
        start = m.end()
    delen.append(tekst[start:].strip())
    return [d for d in delen if d]


# ----------------------------------------------------------------------------- modellen

def model_map():
    return os.environ.get("RECIPAI_MODELLEN") or "/var/lib/recipai/modellen"


class Model:
    def __init__(self, pad, meta):
        self.pad = pad
        self.meta = meta
        self.naam = os.path.basename(pad)
        self.bron = meta.get("bron", "")
        self.doel = meta.get("doel", "")
        self.groot = "big" in self.naam
        self._tr = None
        self._sp = None
        self.lock = threading.Lock()

    def bronnen(self):
        return GROEPEN.get(self.bron, [self.bron]) if self.bron != "mul" else ["*"]

    def doelen(self):
        toks = self.meta.get("doeltokens") or []
        if toks:
            return {DRIELETTER.get(t, t): f">>{t}<<" for t in toks}
        return {self.doel: ""}

    def laad(self):
        with self.lock:
            if self._tr is None:
                import ctranslate2
                import sentencepiece as spm
                self._tr = ctranslate2.Translator(self.pad, device="cpu", compute_type="int8",
                                                  inter_threads=1, intra_threads=THREADS)
                self._sp = (spm.SentencePieceProcessor(model_file=os.path.join(self.pad, "source.spm")),
                            spm.SentencePieceProcessor(model_file=os.path.join(self.pad, "target.spm")))
            return self._tr, self._sp

    def los(self):
        with self.lock:
            self._tr = None
            self._sp = None

    def vertaal(self, zinnen_, prefix=""):
        tr, (sp_s, sp_t) = self.laad()
        toks = [([prefix] if prefix else []) + sp_s.encode(z, out_type=str)[:400] + ["</s>"] for z in zinnen_]
        lang = max((len(t) for t in toks), default=10)
        res = tr.translate_batch(toks, beam_size=4, max_batch_size=24, max_decoding_length=min(512, int(lang * 2.2) + 12),
                                 repetition_penalty=1.05, no_repeat_ngram_size=4)
        return [sp_t.decode(r.hypotheses[0]) for r in res]


class Vertaler:
    def __init__(self):
        self.lock = threading.Lock()
        self.modellen = {}
        self.geladen = OrderedDict()
        self.scan_tijd = 0
        self.cache_get, self.cache_put = _cache_lru(50000)
        self.download_lock = threading.Lock()

    # -------------------------------------------------------------- welke modellen zijn er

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
                        gevonden[naam] = self.modellen.get(naam) or Model(pad, json.load(open(meta_p, encoding="utf-8")))
                    except (OSError, ValueError):
                        continue
        with self.lock:
            self.modellen = gevonden
            self.scan_tijd = time.time()

    def runtime_ok(self):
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
        return bool(self.modellen) or bool(_manifest_url())

    # -------------------------------------------------------------- routes

    def _beste(self, bron, doel, modellen):
        kandidaten = []
        for m in modellen.values():
            dl = m.doelen()
            if doel not in dl:
                continue
            br = m.bronnen()
            if bron in br:
                specifiek = 3 if m.bron == bron else 2
            elif "*" in br:
                specifiek = 1
            else:
                continue
            kandidaten.append((specifiek, m.groot, m, dl[doel]))
        if not kandidaten:
            return None
        kandidaten.sort(key=lambda k: (k[0], k[1]), reverse=True)
        return kandidaten[0][2], kandidaten[0][3]

    def route(self, bron, doel, modellen=None):
        """Lijst van (model, doeltoken) om van bron naar doel te komen, of None."""
        modellen = modellen if modellen is not None else self.modellen
        if bron == doel:
            return []
        direct = self._beste(bron, doel, modellen)
        if direct and direct[0].bron == bron:
            return [direct]
        if doel != "en" and bron != "en":
            via1 = self._beste(bron, "en", modellen)
            via2 = self._beste("en", doel, modellen)
            if via1 and via2 and (not direct or via1[0].bron == bron):
                return [via1, via2]
        if direct:
            return [direct]
        if doel == "en" or bron == "en":
            return None
        return None

    def benodigd(self, bron, doel):
        """Welke modellen (namen uit de release) zijn nodig voor deze taal? Voor downloaden op verzoek."""
        man = _manifest()
        if not man:
            return []
        virtueel = {m["naam"]: Model(os.path.join(model_map(), m["naam"]), m) for m in man.get("modellen", [])}
        r = self.route(bron, doel, virtueel)
        return [m.naam for m, _ in r] if r else []

    def zorg_voor(self, bron, doel):
        self.scan()
        if self.route(bron, doel):
            return True
        if os.environ.get("RECIPAI_MODELLEN_DOWNLOAD", "1") == "0":
            return False
        for naam in self.benodigd(bron, doel):
            if naam not in self.modellen:
                download_model(naam)
        self.scan(force=True)
        return bool(self.route(bron, doel))

    # -------------------------------------------------------------- vertalen

    def _model_gebruik(self, m):
        with self.lock:
            self.geladen[m.naam] = m
            self.geladen.move_to_end(m.naam)
            while len(self.geladen) > MAX_GELADEN:
                _, oud = self.geladen.popitem(last=False)
                oud.los()

    def _stap(self, teksten, model, token, bron, doel):
        """Eén vertaalstap voor een lijst teksten (met cache, zinnen knippen en de keukenwoordenlijst)."""
        uit = [None] * len(teksten)
        te_doen = {}
        for i, t in enumerate(teksten):
            key = f"{model.naam}|{token}|{t}"
            c = self.cache_get(key)
            if c is not None:
                uit[i] = c
                continue
            vast = keukentaal.vaste_vertaling(t, bron, doel)
            if vast is not None:
                uit[i] = vast
                continue
            te_doen.setdefault(t, []).append(i)
        if te_doen:
            self._model_gebruik(model)
            uniek = list(te_doen)
            stukken, waar = [], []
            for j, t in enumerate(uniek):
                for z in zinnen(t):
                    voor, bescherm = keukentaal.voorbewerk(z, bron, doel)
                    stukken.append(voor)
                    waar.append((j, bescherm, z))
            vert = model.vertaal(stukken, token) if stukken else []
            per_tekst = [[] for _ in uniek]
            for (j, bescherm, origineel), v in zip(waar, vert):
                per_tekst[j].append(keukentaal.nabewerk(v, bescherm, origineel, bron, doel))
            for j, t in enumerate(uniek):
                res = " ".join(per_tekst[j]).strip() or t
                self.cache_put(f"{model.naam}|{token}|{t}", res)
                for i in te_doen[t]:
                    uit[i] = res
        return uit

    def vertaal(self, teksten, bron, doel):
        if not teksten:
            return []
        if not self.zorg_voor(bron, doel):
            if not self.zorg_voor("mul", doel):
                raise VertaalFout(f"geen_model:{bron}-{doel}")
            bron_route = "mul"
        else:
            bron_route = bron
        route = self.route(bron_route, doel) or self.route("mul", doel)
        if route is None:
            raise VertaalFout(f"geen_route:{bron}-{doel}")
        huidig = list(teksten)
        taal = bron
        for model, token in route:
            stap_doel = DRIELETTER.get(token.strip("><"), model.doel) if token else model.doel
            huidig = self._stap(huidig, model, token, taal, stap_doel)
            taal = stap_doel
        return huidig


# ----------------------------------------------------------------------------- downloaden uit de release

def _manifest_url():
    return os.environ.get("RECIPAI_MODELLEN_URL", "https://github.com/Rudyh0/recipai/releases/download/vertaalmodellen-v1")


_MANIFEST = {"t": 0, "data": None}


def _manifest():
    if _MANIFEST["data"] is not None and time.time() - _MANIFEST["t"] < 3600:
        return _MANIFEST["data"]
    lokaal = os.path.join(model_map(), "manifest.json")
    data = None
    if os.path.exists(lokaal):
        try:
            data = json.load(open(lokaal, encoding="utf-8"))
        except ValueError:
            data = None
    if data is None and _manifest_url() and os.environ.get("RECIPAI_MODELLEN_DOWNLOAD", "1") != "0":
        try:
            with urllib.request.urlopen(_manifest_url() + "/manifest.json", timeout=20) as r:  # noqa: S310 (vast adres)
                data = json.loads(r.read().decode("utf-8"))
            os.makedirs(model_map(), exist_ok=True)
            json.dump(data, open(lokaal, "w", encoding="utf-8"))
        except (OSError, ValueError):
            data = None
    _MANIFEST.update(t=time.time(), data=data)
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
                t.extractall(uitpak)  # noqa: S202 (gecontroleerd hierboven)
            shutil.rmtree(doel, ignore_errors=True)
            os.replace(os.path.join(uitpak, naam), doel)
            shutil.rmtree(uitpak, ignore_errors=True)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


VERTALER = Vertaler()
