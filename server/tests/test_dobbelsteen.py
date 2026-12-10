"""De dobbelsteen: een willekeurig gerecht van een soort, ook van anderen, zonder te zeggen van wie."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("RECIPAI_LOG", "0")
from recipai import labels, web  # noqa: E402
from test_diners import Klant, recept  # noqa: E402


class Dobbelsteen(unittest.TestCase):
    """Elke test met een eigen, lege database."""

    def setUp(self):
        self.map = tempfile.mkdtemp()
        self.oude_grens = web.LIMITS["register"]
        web.LIMITS["register"] = (200, 3600)
        self.app = web.App(os.path.join(self.map, "t.db"))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(self.app))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.n = 0

    def tearDown(self):
        web.LIMITS["register"] = self.oude_grens
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.map, ignore_errors=True)

    def nieuw(self, naam):
        self.n += 1
        k = Klant(self.url)
        k.email = f"{naam.lower()}{self.n}@voorbeeld.nl"
        s, d = k.call("POST", "/api/register", {"email": k.email, "password": "geheim123", "name": naam})
        self.assertEqual(s, 200, d)
        k.id = d["user"]["id"]
        return k

    def recept(self, k, titel, **extra):
        s, d = k.call("POST", "/api/recipes", {"recipe": recept(titel, ["1 ui"], **extra)})
        self.assertEqual(s, 200, d)
        return d["id"]

    def gooi(self, k, soort, niet=()):
        return k.call("GET", f"/api/dobbelsteen?soort={soort}" + (f"&niet={','.join(niet)}" if niet else ""))

    def test_dobbelen(self):
        anna, ben, kees = self.nieuw("Anna"), self.nieuw("Ben"), self.nieuw("Kees")
        r_tiramisu = self.recept(anna, "Tiramisu", notes="Voor de verjaardag van mijn moeder", author="Anna")
        self.recept(anna, "Lasagne al forno")
        self.recept(ben, "Tomatensoep")
        self.recept(ben, "Bananenbrood", notes="Recept van oma Jansen")
        self.recept(ben, "Pasta carbonara", source_url="https://www.voorbeeld.nl/carbonara/")
        self.recept(anna, "Spaghetti carbonara", source_url="http://voorbeeld.nl/carbonara")  # hetzelfde gerecht
        self.recept(kees, "Bitterballen")

        # Inloggen nodig; de soort moet bestaan
        self.assertEqual(Klant(self.url).call("GET", "/api/dobbelsteen?soort=snack")[0], 401)
        self.assertEqual(self.gooi(anna, "ontbijt"), (400, {"error": "soort_onbekend"}))

        # Ben gooit een nagerecht: de tiramisu van Anna, zonder naam en zonder notities
        s, d = self.gooi(ben, "nagerecht")
        self.assertEqual(s, 200, d)
        self.assertEqual((d["recept"]["title"], d["id"], d["aantal"]), ("Tiramisu", None, 1))
        self.assertNotIn("notes", d["recept"])
        self.assertNotIn("author", d["recept"])
        self.assertNotIn("Anna", json.dumps(d))
        self.assertNotIn(anna.email, json.dumps(d))
        # Anna gooit hetzelfde: haar eigen recept, met id en notities
        s, d = self.gooi(anna, "nagerecht")
        self.assertEqual((d["id"], d["recept"]["notes"]), (r_tiramisu, "Voor de verjaardag van mijn moeder"))

        # Elke soort
        self.assertEqual(self.gooi(kees, "voorgerecht")[1]["recept"]["title"], "Tomatensoep")
        self.assertEqual(self.gooi(kees, "bakken")[1]["recept"]["title"], "Bananenbrood")
        self.assertEqual(self.gooi(anna, "snack")[1]["recept"]["title"], "Bitterballen")

        # Hoofdgerechten: de carbonara telt één keer (dezelfde pagina bij Anna en Ben); bij Anna is het haar eigen
        gezien, titels = [], []
        for _ in range(2):
            s, d = self.gooi(anna, "hoofdgerecht", gezien)
            self.assertEqual((s, d["aantal"]), (200, 2))
            gezien.append(d["sleutel"])
            titels.append(d["recept"]["title"])
            if "carbonara" in d["recept"]["title"]:
                self.assertEqual(d["recept"]["title"], "Spaghetti carbonara")
                self.assertIsNotNone(d["id"])
        self.assertEqual(len(set(gezien)), 2)  # met niet: eerst alles een keer
        self.assertEqual(sorted(t.split()[0] for t in titels), ["Lasagne", "Spaghetti"])
        # Alles gezien: dan weer alles, maar niet meteen hetzelfde als net
        for _ in range(5):
            s, d = self.gooi(anna, "hoofdgerecht", gezien)
            self.assertNotEqual(d["sleutel"], gezien[-1])

        # Kees zet de dobbelsteen uit voor zijn recepten: anderen krijgen zijn bitterballen niet meer, hijzelf wel
        s, me = kees.call("GET", "/api/me")
        self.assertTrue(me["user"]["dobbelsteen"])
        s, me = kees.call("PATCH", "/api/me", {"dobbelsteen": False})
        self.assertEqual((s, me["user"]["dobbelsteen"]), (200, False))
        self.assertEqual(self.gooi(anna, "snack"), (200, {"leeg": True}))
        self.assertEqual(self.gooi(kees, "snack")[1]["recept"]["title"], "Bitterballen")
        kees.call("PATCH", "/api/me", {"dobbelsteen": True})
        self.assertEqual(self.gooi(anna, "snack")[0], 200)

    def test_oudere_recepten_zonder_labels(self):
        """Recepten van voor de labels krijgen ze bij het dobbelen alsnog (en houden ze)."""
        lien = self.nieuw("Lien")
        rid = self.recept(lien, "Appeltaart")
        with self.app.db.connect() as c:
            data = json.loads(c.execute("SELECT data FROM recipes WHERE id = ?", (rid,)).fetchone()[0])
            data.pop("labels", None)
            c.execute("UPDATE recipes SET data = ? WHERE id = ?", (json.dumps(data), rid))
        s, d = self.gooi(lien, "bakken")
        self.assertEqual((s, d["recept"]["title"]), (200, "Appeltaart"))
        with self.app.db.connect() as c:
            data = json.loads(c.execute("SELECT data FROM recipes WHERE id = ?", (rid,)).fetchone()[0])
        self.assertIn("gebak", data["labels"]["soort"])
        # Labels van een oudere versie (zonder "v") worden ook opnieuw uitgerekend: "Kruidcake" werd vroeger niet herkend
        rid2 = self.recept(lien, "Kruidcake")
        with self.app.db.connect() as c:
            data = json.loads(c.execute("SELECT data FROM recipes WHERE id = ?", (rid2,)).fetchone()[0])
            data["labels"] = {"soort": [], "keuken": [], "gang": [], "dieet": []}
            c.execute("UPDATE recipes SET data = ? WHERE id = ?", (json.dumps(data), rid2))
        eerste = self.gooi(lien, "bakken")[1]
        tweede = self.gooi(lien, "bakken", [eerste["sleutel"]])[1]
        self.assertEqual({eerste["recept"]["title"], tweede["recept"]["title"]}, {"Appeltaart", "Kruidcake"})
        self.assertEqual(eerste["aantal"], 2)
        # Zelf aangepaste labels blijven zoals ze zijn
        s, d = lien.call("POST", "/api/recipes", {"recipe": recept("Boterkoek", ["1 ui"], labels_tekst="snack")})
        self.assertEqual(d["recipe"]["labels"], {"soort": [], "keuken": [], "gang": ["snack"], "dieet": [], "handmatig": True})
        self.assertEqual(self.gooi(lien, "snack")[1]["recept"]["title"], "Boterkoek")
        self.assertNotIn("Boterkoek", {self.gooi(lien, "bakken")[1]["recept"]["title"] for _ in range(8)})

    def test_soorten(self):
        p = labels.dobbelsteen_past
        self.assertTrue(p("voorgerecht", {"gang": ["voorgerecht"]}))
        self.assertTrue(p("voorgerecht", {"gang": ["soep"]}))
        self.assertFalse(p("voorgerecht", {"gang": ["soep", "hoofdgerecht"]}))  # erwtensoep als maaltijd
        self.assertTrue(p("bakken", {"soort": ["gebak"], "gang": ["nagerecht"]}))
        self.assertTrue(p("nagerecht", {"soort": ["gebak"], "gang": ["nagerecht"]}))
        self.assertFalse(p("snack", None))
        s = labels.gerecht_sleutel
        self.assertEqual(s("A", "https://www.voorbeeld.nl/carbonara/?utm=x"), s("B", "http://voorbeeld.nl/carbonara"))
        self.assertEqual(s("Oma's  Appeltaart", ""), s("oma's appeltaart", None))
        self.assertNotEqual(s("Appeltaart", ""), s("Appeltaart", "https://voorbeeld.nl/appeltaart"))


if __name__ == "__main__":
    unittest.main()
