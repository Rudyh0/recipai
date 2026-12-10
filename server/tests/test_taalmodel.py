"""Tests voor de beste laag van de vertaler (het lokale taalmodel), zonder echt model: een nep-llama-server die
antwoordt zoals llama.cpp, een nep-release om het ophalen te testen, en de takenstroom van de API."""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RECIPAI_MODELLEN_DOWNLOAD"] = "0"

from recipai import taalmodel as TM  # noqa: E402
from recipai import translate as T  # noqa: E402

VERTALING = {
    "Greek Baked Meatballs": "Griekse gehaktrolletjes uit de oven",
    "boneless skinless chicken breasts": "kipfilets zonder bot en vel",
    "large egg, lightly beaten": "groot ei, losgeklopt",
    "Preheat the oven to {A}.": "Verwarm de oven voor op {A}.",
    "Take the beef mixture and shape into cylinders about {A} long.":
        "Vorm van het gehaktmengsel langwerpige rolletjes van ongeveer {A}.",
    "For the sauce": "Voor de saus",
    "Simmer for 10 minutes.": "Laat 10 minuten zachtjes koken.",
    "lean ground beef": "Magere rundergehakt",  # een taalmodel begint graag met een hoofdletter
    "parmesan, grated": "Parmezaanse kaas, geraspt",
}


class NepLlama:
    """Antwoordt op /v1/chat/completions met de vertaling per genummerde regel, zoals een taalmodel dat zou doen."""

    WOORDEN = ["meng", "de", "bloem", "met", "een", "kom", "roer", "goed", "bak", "oven", "pan", "zout"]

    def __init__(self, sleutel=None, woorden=False):
        """woorden=True: elk woord wordt een Nederlands woord (zo komt elke regel door de controle), met "NL:" ervoor."""
        self.vragen, self.sleutel, self.fout_bij, self.vertraging, self.woorden = [], sleutel, None, 0, woorden
        self.overslaan = 0  # zoveel regels aan het begin laat de eerstvolgende vraag weg (zoals Gemma 4 E4B soms doet)
        nep = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                # /v1/chat/completions (een chatmodel) of /completion (TranslateGemma: een kant-en-klare opdracht)
                vraag = body["messages"][-1]["content"] if "messages" in body else body["prompt"].replace("<end_of_turn>", "\n")
                nep.vragen.append({"vraag": vraag, "auth": self.headers.get("Authorization"), "body": body, "pad": self.path})
                if nep.sleutel and self.headers.get("Authorization") != f"Bearer {nep.sleutel}":
                    return self._stuur(401, {"error": "geen toegang"})
                if nep.fout_bij and nep.fout_bij in vraag:
                    return self._stuur(500, {"error": "kapot"})
                time.sleep(nep.vertraging)
                regels = []
                for m in re.finditer(r"^\[(\d+)\] (.*)$", vraag, re.M):
                    tekst = m.group(2)
                    if "{A}" in tekst and "oven" in tekst and "omrekenen" in vraag:
                        uit = "Verwarm de oven voor op 200 °C."  # rekent om: moet afgekeurd worden
                    elif nep.woorden:
                        teller = iter(range(10 ** 6))
                        uit = "NL: " + re.sub(r"(?<!\{)\b[A-Za-z][A-Za-z'-]+\b(?!\})",
                                              lambda w: NepLlama.WOORDEN[next(teller) % len(NepLlama.WOORDEN)], tekst)
                    elif re.match(r"Step number (\d+) of this long recipe, stir well\.$", tekst):
                        uit = re.sub(r"Step number (\d+) .*", r"Stap \1 van dit lange recept: goed roeren.", tekst)
                    else:
                        uit = VERTALING.get(tekst, f"NL {tekst}")
                    if int(m.group(1)) <= nep.overslaan:
                        continue
                    regels.append(f"[{m.group(1)}] {uit}")
                nep.overslaan = 0
                if "prompt" in body:
                    return self._stuur(200, {"content": "\n".join(regels)})
                antwoord = "<think>\n</think>\n" + "\n".join(regels)
                self._stuur(200, {"choices": [{"message": {"role": "assistant", "content": antwoord}}]})

            def _stuur(self, status, data):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


class Omgeving:
    def __init__(self, **env):
        self.env = env

    def __enter__(self):
        self.oud = {k: os.environ.get(k) for k in self.env}
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def __exit__(self, *a):
        for k, v in self.oud.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class Vraag(unittest.TestCase):
    def test_onderdelen_en_nummers(self):
        v = TM.maak_vraag([("titel", "Soup"), ("ingr", "2 onions"), ("kop", "For the sauce"), ("ingr", "salt"),
                           ("stap", "Stir."), ("kop", "Serving"), ("stap", "Serve hot.")], "en")
        self.assertIn("uit het Engels naar het Nederlands", v)
        delen = v.split("\n")
        self.assertEqual([x for x in delen if x.isupper()], ["TITEL", "INGREDIËNTEN", "BEREIDING"])
        self.assertLess(delen.index("[3] For the sauce"), delen.index("BEREIDING"))  # kopje hoort bij de ingrediënten
        self.assertGreater(delen.index("[6] Serving"), delen.index("BEREIDING"))

    def test_context_bij_een_later_stuk(self):
        v = TM.maak_vraag([("stap", "Stir.")], "fr", context="Coq  au vin")
        self.assertIn('(Dit is een deel van het recept "Coq au vin".)', v)

    def test_antwoord_lezen(self):
        uit = TM.lees_antwoord("<think>hmm [1] nee</think>\nHier is het:\n[1] **Soep**\n- [3] Roer.\n[9] te veel\n[1] dubbel", 3)
        self.assertEqual(uit, ["Soep", None, "Roer."])

    def test_controle(self):
        c = TM.controleer
        self.assertEqual(c("Preheat the oven to 400°F.", "Verwarm de oven voor op 400°F.", "en"), "Verwarm de oven voor op 400°F.")
        self.assertIsNone(c("Preheat the oven to 400°F.", "Verwarm de oven voor op 200 °C.", "en"))  # omgerekend
        self.assertIsNone(c("Bake 1 ½ hours.", "Bak 1 uur.", "en"))  # getal kwijt
        self.assertEqual(c("Bake 1 ½ hours.", "Bak 1 1/2 uur.", "en"), "Bak 1 1/2 uur.")
        self.assertIsNone(c("Whisk the eggs with the sugar until fluffy.", "Whisk the eggs with the sugar.", "en"))
        self.assertIsNone(c("Stir the sauce well and let it simmer.", "Roer roer roer roer roer de saus.", "en"))
        self.assertIsNone(c("Stir the sauce well and let it simmer gently.", "Roer.", "en"))
        self.assertIsNone(c("Mélangez bien la sauce.", "Mélangez bien la sauce.", "fr"))
        self.assertEqual(c("Tarte fine aux pommes", "Tarte fine aux pommes", "fr", soort="titel"), "Tarte fine aux pommes")
        self.assertIsNone(c("Easy Weeknight Lemon Chicken", "Easy Weeknight Lemon Chicken", "en", soort="titel"))

    def test_maten_als_code(self):
        t, maten = TM.bescherm("Preheat the oven to 400°F and grease a 9x13-inch dish; bake 25 minutes. Add 1 1/2 lbs chicken.")
        self.assertEqual(t, "Preheat the oven to {A} and grease a {B} dish; bake 25 minutes. Add {C} chicken.")
        self.assertEqual(maten, ["400°F", "9x13-inch", "1 1/2 lbs"])
        self.assertEqual(TM.herstel("Verwarm de oven voor op {a}, vet een schaal van { B } in. Voeg {C} kip toe.", maten),
                         "Verwarm de oven voor op 400°F, vet een schaal van 9x13-inch in. Voeg 1 1/2 lbs kip toe.")
        self.assertIsNone(TM.herstel("Verwarm de oven voor op {A}. Voeg {C} kip toe.", maten))  # code kwijt
        self.assertIsNone(TM.herstel("Op {A} en {A}, {B}, {C}.", maten))  # dubbel
        self.assertIsNone(TM.herstel("Op {A}, {B}, {C} en {D}.", maten))  # verzonnen
        self.assertEqual(TM.herstel("Bak ongeveer {6} minuten op {A}.", ["400°F"]), "Bak ongeveer 6 minuten op 400°F.")
        self.assertIsNone(TM.herstel("Bak {ongeveer} op {A}.", ["400°F"]))
        self.assertEqual(TM.bescherm("Stir well."), ("Stir well.", []))

    def test_stukken(self):
        items = [("stap", "x" * 40)] * 10
        st = TM.stukken(items, max_tekens=100)
        self.assertEqual([len(s) for s in st], [2, 2, 2, 2, 2])
        self.assertEqual(TM.stukken([("stap", "x" * 500)], max_tekens=100), [[("stap", "x" * 500)]])


class Dienst(unittest.TestCase):
    def setUp(self):
        self.llama = NepLlama()

    def tearDown(self):
        self.llama.stop()

    def test_heel_recept(self):
        items = [("titel", "Greek Baked Meatballs"), ("ingr", "boneless skinless chicken breasts"),
                 ("ingr", "large egg, lightly beaten"), ("stap", "Preheat the oven to 400°F."),
                 ("stap", "Take the beef mixture and shape into cylinders about 3 inches long.")]
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_SLEUTEL=None):
            uit = TM.vertaal(items, "en")
        self.assertEqual(uit[1], "kipfilets zonder bot en vel")
        self.assertEqual(uit[3], "Verwarm de oven voor op 400°F.")
        self.assertEqual(uit[4], "Vorm van het gehaktmengsel langwerpige rolletjes van ongeveer 3 inches.")
        self.assertEqual(len(self.llama.vragen), 1)
        self.assertIn("[4] Preheat the oven to {A}.", self.llama.vragen[0]["vraag"])  # maten gaan als code naar het model
        body = self.llama.vragen[0]["body"]
        self.assertEqual(body["temperature"], 0)
        self.assertIn("Je bent een ervaren vertaler", body["messages"][0]["content"])
        self.assertIsNone(self.llama.vragen[0]["auth"])

    def test_translategemma(self):
        """Een model dat alleen vertaalt, krijgt zijn eigen vaste opdracht met de genummerde regels (en de codes)."""
        items = [("titel", "Greek Baked Meatballs"), ("ingr", "boneless skinless chicken breasts"), ("stap", "Preheat the oven to 400°F.")]
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_NAAM="translategemma-4b", RECIPAI_TAALMODEL_STIJL=None):
            self.assertEqual(TM.stijl(), "translategemma")
            uit = TM.vertaal(items, "en")
        self.assertEqual(uit[1:], ["kipfilets zonder bot en vel", "Verwarm de oven voor op 400°F."])
        v = self.llama.vragen[0]
        self.assertEqual(v["pad"], "/completion")
        prompt = v["body"]["prompt"]
        self.assertTrue(prompt.startswith("<start_of_turn>user\nYou are a professional English (en) to Dutch (nl) translator."))
        self.assertIn("into Dutch:\n\n\n[1] Greek Baked Meatballs\n[2] boneless skinless chicken breasts\n[3] Preheat the oven to {A}.<end_of_turn>",
                      prompt)
        self.assertTrue(prompt.endswith("<end_of_turn>\n<start_of_turn>model\n"))
        self.assertNotIn("Je bent een ervaren vertaler", prompt)
        self.assertEqual((v["body"]["temperature"], v["body"]["stop"]), (0, ["<end_of_turn>"]))
        with Omgeving(RECIPAI_TAALMODEL_NAAM="gemma-3-12b", RECIPAI_TAALMODEL_STIJL=None):
            self.assertEqual(TM.stijl(), "chat")
        with Omgeving(RECIPAI_TAALMODEL_NAAM="iets", RECIPAI_TAALMODEL_STIJL="translategemma"):
            self.assertEqual(TM.stijl(), "translategemma")

    def test_overgeslagen_regels_nog_een_keer(self):
        """Laat het model de titel en de ingrediënten weg, dan worden die nog een keer apart gevraagd (met de titel)."""
        self.llama.overslaan = 2
        items = [("titel", "Greek Baked Meatballs"), ("ingr", "boneless skinless chicken breasts"),
                 ("stap", "Preheat the oven to 400°F."), ("stap", "Simmer for 10 minutes.")]
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_SLEUTEL=None, RECIPAI_TAALMODEL_NAAM=None):
            uit = TM.vertaal(items, "en")
        self.assertEqual(uit, ["Griekse gehaktrolletjes uit de oven", "kipfilets zonder bot en vel",
                               "Verwarm de oven voor op 400°F.", "Laat 10 minuten zachtjes koken."])
        self.assertEqual(len(self.llama.vragen), 2)
        tweede = self.llama.vragen[1]["vraag"]
        self.assertIn("[1] Greek Baked Meatballs\n", tweede)
        self.assertIn("[2] boneless skinless chicken breasts", tweede)
        self.assertNotIn("Preheat", tweede)
        self.assertIn("Geef alle 2 regels terug, van [1] tot en met [2]", tweede)
        # Alleen een ingrediënt overgeslagen: dan gaat de titel als context mee
        self.llama.vragen.clear()
        self.llama.overslaan = 0
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_SLEUTEL=None, RECIPAI_TAALMODEL_NAAM=None):
            self.llama.overslaan = 2
            uit = TM.vertaal([("ingr", "boneless skinless chicken breasts"), ("ingr", "large egg, lightly beaten"),
                              ("titel", "Greek Baked Meatballs")], "en")
        self.assertEqual(uit, ["kipfilets zonder bot en vel", "groot ei, losgeklopt", "Griekse gehaktrolletjes uit de oven"])
        self.assertIn('(Dit is een deel van het recept "Greek Baked Meatballs".)', self.llama.vragen[1]["vraag"])

    def test_sleutel(self):
        self.llama.sleutel = "geheim-123456789"
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_SLEUTEL=None):
            with self.assertRaises(TM.TaalmodelFout):
                TM.vertaal([("stap", "Simmer for 10 minutes.")], "en")
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_SLEUTEL="geheim-123456789"):
            self.assertEqual(TM.vertaal([("stap", "Simmer for 10 minutes.")], "en"), ["Laat 10 minuten zachtjes koken."])
        self.assertEqual(self.llama.vragen[-1]["auth"], "Bearer geheim-123456789")

    def test_omrekenen_wordt_afgekeurd(self):
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url):
            uit = TM.vertaal([("titel", "Niet omrekenen"), ("stap", "Preheat the oven to 400°F.")], "en")
        self.assertIsNone(uit[1])

    def test_lang_recept_in_stukken(self):
        items = [("titel", "Greek Baked Meatballs")] + [("stap", f"Step number {i} of this long recipe, stir well.") for i in range(40)]
        oud = TM.STUK
        TM.STUK = 400
        try:
            with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url):
                self.llama.fout_bij = "Step number 20 "
                uit = TM.vertaal(items, "en")
        finally:
            TM.STUK = oud
        self.assertGreater(len(self.llama.vragen), 3)
        self.assertNotIn("Dit is een deel", self.llama.vragen[0]["vraag"])
        self.assertIn('(Dit is een deel van het recept "Greek Baked Meatballs".)', self.llama.vragen[1]["vraag"])
        self.assertEqual(uit[0], "Griekse gehaktrolletjes uit de oven")
        self.assertEqual(uit[1], "Stap 0 van dit lange recept: goed roeren.")
        self.assertIsNone(uit[21])  # dat stuk mislukte: houdt de snelle vertaling
        self.assertEqual(sum(x is None for x in uit), len(next(s for s in TM.stukken(items, 400) if items[21] in s)))

    def test_alles_mislukt(self):
        with Omgeving(RECIPAI_TAALMODEL_URL="http://127.0.0.1:9"):
            with self.assertRaises(TM.TaalmodelFout):
                TM.vertaal([("stap", "Stir.")], "en", timeout=2)
        with Omgeving(RECIPAI_TAALMODEL_URL=None):
            self.assertFalse(TM.beschikbaar())
            with self.assertRaises(TM.TaalmodelFout):
                TM.vertaal([("stap", "Stir.")], "en")


# ----------------------------------------------------------------------------- ophalen uit de release

class NepRelease:
    def __init__(self, bestanden):
        self.map = tempfile.mkdtemp()
        for naam, data in bestanden.items():
            with open(os.path.join(self.map, naam), "wb") as f:
                f.write(data)
        self.aanvragen, self.paden = [], []
        self.kapot = set()
        nep = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                naam = self.path.rsplit("/", 1)[-1]
                nep.aanvragen.append(naam)
                nep.paden.append(self.path)
                pad = os.path.join(nep.map, naam)
                if not os.path.isfile(pad):
                    self.send_response(404)
                    self.end_headers()
                    return
                data = open(pad, "rb").read()
                if naam in nep.kapot:
                    data = data[:-1] + bytes([data[-1] ^ 1])
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/download"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.map, ignore_errors=True)


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Ophalen(unittest.TestCase):
    def setUp(self):
        self.model = os.urandom(250_000)
        self.delen = [self.model[i:i + 100_000] for i in range(0, len(self.model), 100_000)]
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for naam, data in (("llama-server", b"#!/bin/sh\necho llama\n"), ("libllama.so", b"lib")):
                info = tarfile.TarInfo(naam)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        self.tar = buf.getvalue()
        bestanden = {f"proef.gguf.deel{i:02d}": d for i, d in enumerate(self.delen)}
        bestanden["llama-server-linux-x64.tar.gz"] = self.tar
        bestanden["llama-server-linux-arm64.tar.gz"] = self.tar
        self.rel = NepRelease(bestanden)
        self.man = {
            "release": self.rel.url, "llama_cpp": "b1",
            "server": {a: {"bestand": f"llama-server-linux-{a}.tar.gz", "sha256": sha(self.tar)} for a in ("x64", "arm64")},
            "modellen": [
                {"naam": "groot", "grootte": 9_000_000_000, "sha256": "0" * 64, "min_geheugen_mb": 15000, "min_kernen": 4, "delen": []},
                {"naam": "proef", "grootte": len(self.model), "sha256": sha(self.model), "min_geheugen_mb": 7000, "min_kernen": 2,
                 "delen": [{"bestand": f"proef.gguf.deel{i:02d}", "sha256": sha(d), "grootte": len(d)} for i, d in enumerate(self.delen)]},
            ]}
        self.doel = tempfile.mkdtemp()
        self.stil = lambda tekst: None

    def tearDown(self):
        self.rel.stop()
        shutil.rmtree(self.doel, ignore_errors=True)

    def test_kiezen(self):
        self.assertEqual(TM.kies(16000, 8, 50_000, self.man), "groot")
        self.assertEqual(TM.kies(16000, 2, 50_000, self.man), "proef")  # te weinig kernen voor het grote model
        self.assertEqual(TM.kies(16000, 8, 5_000, self.man), "proef")  # te weinig schijfruimte
        self.assertEqual(TM.kies(7800, 4, 50_000, self.man), "proef")
        self.assertIsNone(TM.kies(4000, 4, 50_000, self.man))
        self.man["modellen"][1]["auto"] = False  # alleen op verzoek
        self.assertIsNone(TM.kies(7800, 4, 50_000, self.man))

    def test_ruimte_maken_voor_een_nieuw_model(self):
        """Te krap voor het nieuwe model naast het oude: dan gaat het oude eerst weg (zoals kies() al rekende)."""
        from collections import namedtuple
        Schijf = namedtuple("Schijf", "total used free")
        oud = os.path.join(self.doel, "gemma-oud.gguf")
        with open(oud, "wb") as f:
            f.truncate(200 * 1024 * 1024)  # een leeg (sparse) bestand van 200 MB
        open(oud + ".sha256", "w").write("x")
        echt = TM.shutil.disk_usage
        TM.shutil.disk_usage = lambda pad: Schijf(0, 0, (600 if not os.path.exists(oud) else 150) * 1024 * 1024)
        try:
            pad = TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        finally:
            TM.shutil.disk_usage = echt
        self.assertEqual(open(pad, "rb").read(), self.model)
        self.assertFalse(os.path.exists(oud) or os.path.exists(oud + ".sha256"))
        # Ook met het oude model weg te krap: dan blijft het oude staan en volgt een duidelijke fout
        with open(oud, "wb") as f:
            f.truncate(10 * 1024 * 1024)
        os.remove(pad)
        os.remove(pad + ".sha256")
        TM.shutil.disk_usage = lambda pad: Schijf(0, 0, 150 * 1024 * 1024)
        try:
            with self.assertRaises(TM.TaalmodelFout) as fout:
                TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        finally:
            TM.shutil.disk_usage = echt
        self.assertIn("te weinig schijfruimte", str(fout.exception))
        self.assertTrue(os.path.exists(oud))

    def test_model_uit_een_eigen_release(self):
        """Een model kan in een andere release staan dan llama-server (een ouder model blijft in de oude release)."""
        self.man["modellen"][1]["release"] = self.rel.url + "-v1"
        TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        modelpaden = [p for p in self.rel.paden if ".gguf." in p]
        self.assertEqual(len(modelpaden), len(self.delen))
        self.assertTrue(all(p.startswith("/download-v1/") for p in modelpaden), modelpaden)
        TM.haal_server(self.doel, self.man)
        self.assertTrue(any(p.startswith("/download/llama-server") for p in self.rel.paden))

    def test_model_in_stukken(self):
        pad = TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        self.assertEqual(open(pad, "rb").read(), self.model)
        self.assertTrue(TM.model_klaar(self.doel, self.man["modellen"][1]))
        n = len(self.rel.aanvragen)
        TM.haal_model("proef", self.doel, self.man, toon=self.stil)  # staat er al: niets ophalen
        self.assertEqual(len(self.rel.aanvragen), n)

    def test_verder_na_onderbreking(self):
        with open(os.path.join(self.doel, ".proef.gguf.deel"), "wb") as f:
            f.write(self.delen[0] + self.delen[1][:5000] + b"rommel")
        TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        self.assertEqual(self.rel.aanvragen, ["proef.gguf.deel01", "proef.gguf.deel02"])
        self.assertEqual(open(TM.model_pad(self.doel, "proef"), "rb").read(), self.model)

    def test_beschadigd_stuk(self):
        self.rel.kapot.add("proef.gguf.deel01")
        oud = time.sleep
        time.sleep = lambda s: None
        try:
            with self.assertRaises(TM.TaalmodelFout):
                TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        finally:
            time.sleep = oud
        self.assertFalse(os.path.exists(TM.model_pad(self.doel, "proef")))
        self.assertEqual(os.path.getsize(os.path.join(self.doel, ".proef.gguf.deel")), len(self.delen[0]))  # goede deel blijft
        self.rel.kapot.clear()
        TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        self.assertEqual(open(TM.model_pad(self.doel, "proef"), "rb").read(), self.model)

    def test_oude_modellen_opruimen(self):
        open(os.path.join(self.doel, "ander.gguf"), "wb").write(b"oud")
        open(os.path.join(self.doel, "ander.gguf.sha256"), "w").write("x")
        TM.haal_model("proef", self.doel, self.man, toon=self.stil)
        self.assertEqual(sorted(os.listdir(self.doel)), ["proef.gguf", "proef.gguf.sha256"])

    def test_server(self):
        pad = TM.haal_server(self.doel, self.man, toon=self.stil)
        self.assertEqual(open(os.path.join(pad, "llama-server"), "rb").read(), b"#!/bin/sh\necho llama\n")
        self.assertTrue(os.access(os.path.join(pad, "llama-server"), os.X_OK))
        n = len(self.rel.aanvragen)
        TM.haal_server(self.doel, self.man, toon=self.stil)
        self.assertEqual(len(self.rel.aanvragen), n)

    def test_onveilig_archief(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            info = tarfile.TarInfo("../buiten")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
        kwaad = buf.getvalue()
        with open(os.path.join(self.rel.map, "llama-server-linux-x64.tar.gz"), "wb") as f:
            f.write(kwaad)
        with open(os.path.join(self.rel.map, "llama-server-linux-arm64.tar.gz"), "wb") as f:
            f.write(kwaad)
        man = {**self.man, "server": {a: {"bestand": f"llama-server-linux-{a}.tar.gz", "sha256": sha(kwaad)} for a in ("x64", "arm64")}}
        with self.assertRaises(TM.TaalmodelFout):
            TM.haal_server(self.doel, man, toon=self.stil)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.doel), "buiten")))

    def test_manifest_in_de_repo(self):
        man = TM.manifest()
        self.assertTrue(man["release"].startswith("https://github.com/Rudyh0/recipai/releases/download/"))
        self.assertIn("x64", man["server"])
        for m in man["modellen"]:
            self.assertEqual(sum(d["grootte"] for d in m["delen"]), m["grootte"])
            self.assertTrue(all(len(d["sha256"]) == 64 for d in m["delen"]))
            self.assertTrue(all(d["grootte"] < 2 * 1024 ** 3 for d in m["delen"]))
        auto = [m for m in man["modellen"] if m.get("auto", True)]
        mins = [m["min_geheugen_mb"] for m in auto]
        self.assertEqual(mins, sorted(mins, reverse=True))  # beste (grootste) eerst
        self.assertTrue(auto, "minstens één model dat de installer zelf kiest")


# ----------------------------------------------------------------------------- de API: snel, daarna verfijnd

class NepSnel:
    """De snelle vertaler (OPUS-MT) zonder modellen."""

    def beschikbaar(self):
        return True

    def vertaal(self, items, bron, doel):
        return [f"snel {t}" for _, t in items]


class Takenstroom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from recipai import web
        cls.llama = NepLlama()
        cls.map = tempfile.mkdtemp()
        cls.oud_vertaler = T.VERTALER
        T.VERTALER = NepSnel()
        cls.app = web.App(os.path.join(cls.map, "t.db"))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(cls.app))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.llama.stop()
        T.VERTALER = cls.oud_vertaler
        shutil.rmtree(cls.map, ignore_errors=True)

    def call(self, method, pad, body=None):
        req = urllib.request.Request(self.url + pad, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "X-RecipAI": "1"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    RECEPT = {"title": "Greek Baked Meatballs", "lang": "en",
              "ingredient_groups": [{"name": "", "items": ["2 boneless skinless chicken breasts", "1 large egg, lightly beaten"]}],
              "instruction_groups": [{"name": "", "steps": ["Preheat the oven to 400°F.", "Simmer for 10 minutes."]}]}

    def test_hoofdletter_achter_de_hoeveelheid(self):
        """"1 lb Magere rundergehakt" wordt "1 lb magere rundergehakt"; een eigennaam houdt zijn hoofdletter."""
        h = T._zelfde_hoofdletter
        self.assertEqual(h("Magere rundergehakt", "mager rundergehakt"), "magere rundergehakt")
        self.assertEqual(h("Parmezaanse kaas", "Parmezaanse kaas"), "Parmezaanse kaas")
        self.assertEqual(h("EL mosterd", "el mosterd"), "EL mosterd")
        self.assertEqual(h("zout", "Zout"), "zout")
        oud = T.VERTALER
        T.VERTALER = type("Snel", (), {"beschikbaar": lambda self: True,
                                       "vertaal": lambda self, items, bron, doel: [
                                           {"lean ground beef": "mager rundergehakt",
                                            "parmesan, grated": "Parmezaanse kaas, geraspt"}.get(t, t) for _, t in items]})()
        try:
            with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_NAAM="proef", RECIPAI_TRANSLATE=None):
                rec = {"title": "Greek Baked Meatballs", "lang": "en",
                       "ingredient_groups": [{"name": "", "items": ["1 lb lean ground beef", "50 g parmesan, grated"]}],
                       "instruction_groups": [{"name": "", "steps": ["Simmer for 10 minutes."]}]}
                uit = T.translate_recipe(rec, "nl", kwaliteit="beste")
        finally:
            T.VERTALER = oud
        self.assertEqual(uit["ingredient_groups"][0]["items"], ["1 lb magere rundergehakt", "50 g Parmezaanse kaas, geraspt"])

    def test_snel_en_daarna_verfijnd(self):
        with Omgeving(RECIPAI_TAALMODEL_URL=None, RECIPAI_TRANSLATE=None):
            s, d = self.call("GET", "/api/status")
            self.assertEqual((d["translate"], d["translate_beste"]), (True, False))
            s, d = self.call("POST", "/api/translate", {"recipe": self.RECEPT, "lang": "nl", "kwaliteit": "beste"})
            self.assertEqual((s, d["error"]), (400, "translate_disabled"))
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_NAAM="proef", RECIPAI_TRANSLATE=None):
            s, d = self.call("GET", "/api/status")
            self.assertTrue(d["translate_beste"])
            s, d = self.call("POST", "/api/translate", {"recipe": self.RECEPT, "lang": "nl"})
            self.assertEqual(s, 200)
            self.assertFalse(d.get("beste"))
            self.assertEqual(d["recipe"]["ingredient_groups"][0]["items"][0], "2 snel boneless skinless chicken breasts")
            s, d = self.call("POST", "/api/translate", {"recipe": self.RECEPT, "lang": "nl", "kwaliteit": "beste"})
            self.assertEqual(s, 202)
            taak = d["job"]
            s, d2 = self.call("POST", "/api/translate", {"recipe": self.RECEPT, "lang": "nl", "kwaliteit": "beste"})
            self.assertTrue(d2.get("job") == taak or d2.get("beste"))  # dezelfde vraag: dezelfde taak (of al klaar)
            for _ in range(100):
                s, d = self.call("GET", f"/api/translate/{taak}")
                if d["status"] in ("klaar", "mislukt"):
                    break
                time.sleep(0.05)
            self.assertEqual(d["status"], "klaar")
            r = d["recipe"]
            self.assertEqual(r["title"], "Griekse gehaktrolletjes uit de oven")
            self.assertEqual(r["ingredient_groups"][0]["items"], ["2 kipfilets zonder bot en vel", "1 groot ei, losgeklopt"])
            self.assertEqual(r["instruction_groups"][0]["steps"][1], "Laat 10 minuten zachtjes koken.")
            self.assertEqual(r["translated_from"], "en")
            # Daarna komt de verfijnde vertaling meteen uit de cache.
            s, d = self.call("POST", "/api/translate", {"recipe": self.RECEPT, "lang": "nl"})
            self.assertTrue(d.get("beste"))
            self.assertEqual(d["recipe"]["title"], "Griekse gehaktrolletjes uit de oven")
        s, d = self.call("GET", "/api/translate/bestaatniet")
        self.assertEqual(s, 404)

    def test_taalmodel_onbereikbaar(self):
        with Omgeving(RECIPAI_TAALMODEL_URL="http://127.0.0.1:9", RECIPAI_TRANSLATE=None):
            recept = {**self.RECEPT, "title": "Another recipe"}
            s, d = self.call("POST", "/api/translate", {"recipe": recept, "lang": "nl", "kwaliteit": "beste"})
            self.assertEqual(s, 202)
            taak = d["job"]
            for _ in range(200):
                s, d = self.call("GET", f"/api/translate/{taak}")
                if d["status"] in ("klaar", "mislukt"):
                    break
                time.sleep(0.05)
            self.assertEqual(d["status"], "mislukt")


if __name__ == "__main__":
    unittest.main()
