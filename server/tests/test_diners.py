"""Diners (meerdere recepten met één boodschappenlijst) en zoeken in je receptenboek (labels en tijd)."""
import http.cookiejar
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("RECIPAI_LOG", "0")
from recipai import labels, web  # noqa: E402


def recept(titel, items, **extra):
    return {"title": titel, "servings": 4, "ingredient_groups": [{"name": "", "items": items}],
            "instruction_groups": [{"name": "", "steps": ["Doen."]}], **extra}


class Klant:
    def __init__(self, url):
        self.url = url
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, pad, body=None):
        req = urllib.request.Request(self.url + pad, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-RecipAI": "1"})
        try:
            with self.op.open(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


class Diners(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.map = tempfile.mkdtemp()
        cls.app = web.App(os.path.join(cls.map, "t.db"))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(cls.app))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.map, ignore_errors=True)

    def nieuw(self, email):
        k = Klant(self.url)
        s, d = k.call("POST", "/api/register", {"email": email, "password": "geheim123"})
        self.assertEqual(s, 200, d)
        return k

    def test_diner_bewaren_openen_en_wijzigen(self):
        a = self.nieuw("diner@example.org")
        s, d = a.call("POST", "/api/recipes", {"recipe": recept("Tiramisu", ["4 eieren", "500 g mascarpone"])})
        rid = d["id"]
        diner = {"titel": "Zaterdag", "personen": 6, "gangen": [
            {"naam": "Voorgerecht", "recept": recept("Bruschetta", ["6 tomaten"]), "bron": "https://example.org/bruschetta"},
            {"naam": "Hoofdgerecht", "recept": None},
            {"naam": "Nagerecht", "recept": recept("Tiramisu", ["4 eieren"]), "recept_id": rid},
        ], "afgevinkt": ["tomaat"], "extra": [{"naam": "Bloemen", "sleutel": "extra:1"}]}
        s, d = a.call("POST", "/api/diners", {"diner": diner})
        self.assertEqual(s, 200, d)
        did = d["id"]
        # In de bibliotheek (voor de zijbalk), kort
        s, lib = a.call("GET", "/api/library")
        self.assertEqual([x["titel"] for x in lib["diners"]], ["Zaterdag"])
        self.assertEqual([g["titel"] for g in lib["diners"][0]["gangen"]], ["Bruschetta", "", "Tiramisu"])
        # Het recept uit het receptenboek is later aangepast: het diner toont de nieuwe versie
        a.call("PATCH", f"/api/recipes/{rid}", {"recipe": recept("Tiramisu", ["4 eieren", "500 g mascarpone", "24 lange vingers"])})
        s, d = a.call("GET", f"/api/diners/{did}")
        self.assertEqual(s, 200)
        self.assertEqual(len(d["diner"]["gangen"][2]["recept"]["ingredient_groups"][0]["items"]), 3)
        self.assertEqual(d["diner"]["personen"], 6)
        self.assertEqual(d["diner"]["afgevinkt"], ["tomaat"])
        # Wijzigen
        diner["personen"] = 8
        diner["titel"] = "Zaterdagavond"
        s, d = a.call("PUT", f"/api/diners/{did}", {"diner": diner})
        self.assertEqual((s, d["diner"]["personen"], d["diner"]["titel"]), (200, 8, "Zaterdagavond"))
        # Recept weggegooid: de kopie in het diner blijft
        a.call("DELETE", f"/api/recipes/{rid}")
        s, d = a.call("GET", f"/api/diners/{did}")
        self.assertEqual(d["diner"]["gangen"][2]["recept"]["title"], "Tiramisu")
        self.assertIsNone(d["diner"]["gangen"][2]["recept_id"])
        # Een ander ziet het niet
        b = self.nieuw("ander@example.org")
        self.assertEqual(b.call("GET", f"/api/diners/{did}")[0], 404)
        self.assertEqual(b.call("DELETE", f"/api/diners/{did}")[0], 404)
        # Weggooien
        self.assertEqual(a.call("DELETE", f"/api/diners/{did}")[0], 200)
        self.assertEqual(a.call("GET", f"/api/diners/{did}")[0], 404)

    def test_diner_alleen_met_account_en_geldig(self):
        k = Klant(self.url)
        self.assertEqual(k.call("POST", "/api/diners", {"diner": {"titel": "x"}})[0], 401)
        a = self.nieuw("geldig@example.org")
        s, d = a.call("POST", "/api/diners", {"diner": "geen diner"})
        self.assertEqual((s, d["error"]), (400, "diner_invalid"))
        s, d = a.call("POST", "/api/diners", {"diner": {"titel": "", "personen": 9999, "gangen": [{"naam": "x" * 99, "recept": {"title": ""}}] * 20}})
        self.assertEqual(s, 200)
        self.assertEqual((d["diner"]["titel"], d["diner"]["personen"], len(d["diner"]["gangen"])), ("Diner", None, 12))
        self.assertEqual(len(d["diner"]["gangen"][0]["naam"]), 40)
        self.assertIsNone(d["diner"]["gangen"][0]["recept"])

    def test_bibliotheek_heeft_wat_zoeken_nodig_heeft(self):
        a = self.nieuw("zoek@example.org")
        a.call("POST", "/api/recipes", {"recipe": recept("Spaghetti carbonara", ["400 g spaghetti", "150 g guanciale", "4 eidooiers", "Pecorino"],
                                                         prep_min=10, cook_min=15)})
        a.call("POST", "/api/recipes", {"recipe": recept("Griekse salade", ["4 tomaten", "1 komkommer", "200 g feta", "Kalamata olijven"],
                                                         total_min=15)})
        s, lib = a.call("GET", "/api/library")
        r = {x["title"]: x for x in lib["recipes"]}
        self.assertEqual(r["Spaghetti carbonara"]["tijd"], 25)
        self.assertIn("pasta", r["Spaghetti carbonara"]["labels"]["soort"])
        self.assertIn("Italiaans", r["Spaghetti carbonara"]["labels"]["keuken"])
        self.assertIn("hoofdgerecht", r["Spaghetti carbonara"]["labels"]["gang"])
        self.assertIn("vlees", r["Spaghetti carbonara"]["labels"]["dieet"])
        self.assertIn("Grieks", r["Griekse salade"]["labels"]["keuken"])
        self.assertIn("vegetarisch", r["Griekse salade"]["labels"]["dieet"])
        self.assertIn("guanciale", r["Spaghetti carbonara"]["zoek"])
        # Zelf aangepaste labels blijven staan
        rid = r["Griekse salade"]["id"]
        s, d = a.call("GET", f"/api/recipes/{rid}")
        rec = d["recipe"]
        rec["labels"] = {"soort": ["salade"], "keuken": ["Grieks"], "gang": ["voorgerecht"], "dieet": ["vegetarisch"], "handmatig": True}
        a.call("PATCH", f"/api/recipes/{rid}", {"recipe": rec})
        s, lib = a.call("GET", "/api/library")
        r = {x["title"]: x for x in lib["recipes"]}
        self.assertEqual(r["Griekse salade"]["labels"]["gang"], ["voorgerecht"])
        # In de editor getypt: RecipAI deelt ze zelf in
        rec["labels_tekst"] = "Grieks, salade, Bijgerecht, vegetarisch, zomers"
        a.call("PATCH", f"/api/recipes/{rid}", {"recipe": rec})
        s, d = a.call("GET", f"/api/recipes/{rid}")
        self.assertEqual(d["recipe"]["labels"], {"soort": ["salade", "zomers"], "keuken": ["Grieks"], "gang": ["bijgerecht"],
                                                 "dieet": ["vegetarisch"], "handmatig": True})
        self.assertNotIn("labels_tekst", d["recipe"])


class Labels(unittest.TestCase):
    def test_labels(self):
        def l(titel, items=(), **kw):
            return labels.bereken({"title": titel, "ingredient_groups": [{"items": list(items)}], **kw})
        self.assertEqual(l("Erwtensoep")["soort"], ["soep"])
        self.assertEqual(l("Erwtensoep")["gang"], ["soep"])
        self.assertIn("Nederlands", l("Erwtensoep met rookworst", ["rookworst", "spliterwten"])["keuken"])
        self.assertEqual(l("Pizza margherita", ["mozzarella", "basilicum"])["keuken"], ["Italiaans"])
        self.assertIn("gebak", l("Appeltaart")["soort"])
        self.assertEqual(l("Appeltaart")["gang"], ["nagerecht"])
        self.assertIn("vis", l("Zalm uit de oven", ["2 zalmfilets", "citroen"])["dieet"])
        self.assertIn("vegetarisch", l("Shakshuka", ["6 eieren", "tomaten", "paprika", "komijn"])["dieet"])
        self.assertNotIn("vegetarisch", l("Pasta", ["spaghetti", "guanciale", "pecorino"])["dieet"])
        self.assertEqual(l("Chicken tikka masala", ["chicken", "garam masala", "yogurt"])["keuken"], ["Indiaas"])
        self.assertEqual(l("Moussaka")["keuken"], ["Grieks"])
        self.assertIn("Spaans", l("Paella")["keuken"])
        self.assertEqual(l("Coffee cake")["soort"], ["gebak"])
        self.assertEqual(labels.tijd({"prep_min": 10, "cook_min": 20}), 30)
        self.assertEqual(labels.tijd({"total_min": 45, "prep_min": 10}), 45)
        self.assertIsNone(labels.tijd({}))


if __name__ == "__main__":
    unittest.main()
