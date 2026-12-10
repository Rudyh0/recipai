"""Huishouden: andere gebruikers uitnodigen (op e-mailadres of met een link) en elkaars recepten zien."""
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
from recipai import web  # noqa: E402
from test_diners import Klant, recept  # noqa: E402


class Huishouden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.map = tempfile.mkdtemp()
        cls.oude_grens = web.LIMITS["register"]
        web.LIMITS["register"] = (200, 3600)
        cls.app = web.App(os.path.join(cls.map, "t.db"))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(cls.app))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        web.LIMITS["register"] = cls.oude_grens
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.map, ignore_errors=True)

    def nieuw(self, naam):
        Huishouden.n += 1
        k = Klant(self.url)
        k.email = f"{naam.lower()}{Huishouden.n}@voorbeeld.nl"
        s, d = k.call("POST", "/api/register", {"email": k.email, "password": "geheim123", "name": naam})
        self.assertEqual(s, 200, d)
        return k

    def recept(self, k, titel):
        s, d = k.call("POST", "/api/recipes", {"recipe": recept(titel, ["1 ui"])})
        self.assertEqual(s, 200, d)
        return d["id"]

    def test_uitnodigen_op_email_en_elkaars_recepten_zien(self):
        anna, ben, kees = self.nieuw("Anna"), self.nieuw("Ben"), self.nieuw("Kees")
        r_anna = self.recept(anna, "Lasagne van Anna")
        r_ben = self.recept(ben, "Stamppot van Ben")
        self.recept(kees, "Soep van Kees")
        # Fouten: geen account, jezelf
        self.assertEqual(anna.call("POST", "/api/huishouden/uitnodigingen", {"email": "niemand@voorbeeld.nl"}), (404, {"error": "geen_account"}))
        self.assertEqual(anna.call("POST", "/api/huishouden/uitnodigingen", {"email": anna.email})[1]["error"], "zelf_uitnodigen")
        self.assertEqual(anna.call("POST", "/api/huishouden/uitnodigingen", {"email": "geen-adres"})[1]["error"], "email_invalid")
        # Anna nodigt Ben uit: het huishouden ontstaat vanzelf
        s, d = anna.call("POST", "/api/huishouden/uitnodigingen", {"email": ben.email.upper()})
        self.assertEqual(s, 200, d)
        hh = d["huishouden"]
        self.assertEqual((hh["naam"], hh["ik_eigenaar"], [x["naam"] for x in hh["leden"]]), ("Huishouden van Anna", True, ["Anna"]))
        self.assertEqual([x["email"] for x in hh["uitnodigingen"]], [ben.email])
        # Nog niets te zien voor wie (nog) geen lid is
        self.assertEqual(ben.call("GET", f"/api/recipes/{r_anna}")[0], 404)
        # Ben ziet de uitnodiging (ook in de bibliotheek), Kees niet
        s, lib = ben.call("GET", "/api/library")
        self.assertEqual([(u["huishouden"], u["van"]) for u in lib["uitnodigingen"]], [("Huishouden van Anna", "Anna")])
        self.assertIsNone(lib["huishouden"])
        self.assertEqual(kees.call("GET", "/api/library")[1]["uitnodigingen"], [])
        uid = lib["uitnodigingen"][0]["id"]
        self.assertEqual(kees.call("POST", f"/api/uitnodigingen/{uid}")[0], 404)  # niet voor Kees
        s, d = ben.call("POST", f"/api/uitnodigingen/{uid}")
        self.assertEqual(s, 200, d)
        self.assertEqual([x["naam"] for x in d["huishouden"]["leden"]], ["Anna", "Ben"])
        self.assertEqual((d["huishouden"]["uitnodigingen"], d["uitnodigingen"]), ([], []))
        # Elkaars recepten in de bibliotheek, met van wie ze zijn
        s, lib = anna.call("GET", "/api/library")
        self.assertEqual([(r["title"], r["van"]["naam"]) for r in lib["huishouden"]["recepten"]], [("Stamppot van Ben", "Ben")])
        self.assertEqual([r["title"] for r in lib["recipes"]], ["Lasagne van Anna"])  # eigen recepten apart
        s, lib = ben.call("GET", "/api/library")
        self.assertEqual([r["title"] for r in lib["huishouden"]["recepten"]], ["Lasagne van Anna"])
        self.assertIn("lasagne", lib["huishouden"]["recepten"][0]["zoek"])
        # Lezen mag, aanpassen en weggooien niet (bewerken maakt in de app een kopie)
        s, d = ben.call("GET", f"/api/recipes/{r_anna}")
        self.assertEqual((s, d["recipe"]["title"], d["van"]["naam"], d["alleen_lezen"]), (200, "Lasagne van Anna", "Anna", True))
        self.assertNotIn("share_token", d)
        self.assertEqual(ben.call("PATCH", f"/api/recipes/{r_anna}", {"title": "Van mij"})[0], 404)
        self.assertEqual(ben.call("PUT", f"/api/recipes/{r_anna}", {"recipe": recept("Van mij", ["2 uien"])})[0], 404)
        self.assertEqual(ben.call("DELETE", f"/api/recipes/{r_anna}")[0], 404)
        self.assertEqual(ben.call("POST", f"/api/recipes/{r_anna}/share")[0], 404)
        self.assertEqual(anna.call("GET", f"/api/recipes/{r_anna}")[1]["recipe"]["title"], "Lasagne van Anna")
        # Een kopie bewaren is gewoon een eigen recept
        s, d = ben.call("POST", "/api/recipes", {"recipe": {**ben.call("GET", f"/api/recipes/{r_anna}")[1]["recipe"], "title": "Lasagne (mijn versie)"}})
        self.assertEqual(s, 200)
        self.assertEqual(anna.call("GET", f"/api/recipes/{r_anna}")[1]["recipe"]["title"], "Lasagne van Anna")
        # Kees ziet niets van dit huishouden
        self.assertEqual(kees.call("GET", f"/api/recipes/{r_anna}")[0], 404)
        self.assertEqual(kees.call("GET", f"/api/recipes/{r_ben}")[0], 404)
        # Ben is al lid
        self.assertEqual(anna.call("POST", "/api/huishouden/uitnodigingen", {"email": ben.email})[1]["error"], "al_lid")
        # Alleen de eigenaar mag de naam veranderen en leden verwijderen
        self.assertEqual(ben.call("PATCH", "/api/huishouden", {"naam": "Ben zijn huis"})[0], 403)
        s, d = anna.call("PATCH", "/api/huishouden", {"naam": "  Familie   de Vries "})
        self.assertEqual(d["huishouden"]["naam"], "Familie de Vries")
        ben_id = [x["id"] for x in d["huishouden"]["leden"] if x["naam"] == "Ben"][0]
        anna_id = [x["id"] for x in d["huishouden"]["leden"] if x["naam"] == "Anna"][0]
        self.assertEqual(ben.call("DELETE", f"/api/huishouden/leden/{anna_id}")[0], 403)
        s, d = anna.call("DELETE", f"/api/huishouden/leden/{ben_id}")
        self.assertEqual([x["naam"] for x in d["huishouden"]["leden"]], ["Anna"])
        # Na verwijderen: niets meer te zien
        self.assertEqual(ben.call("GET", f"/api/recipes/{r_anna}")[0], 404)
        self.assertIsNone(ben.call("GET", "/api/library")[1]["huishouden"])
        self.assertEqual(anna.call("GET", "/api/library")[1]["huishouden"]["recepten"], [])

    def test_uitnodigingslink(self):
        eva, finn = self.nieuw("Eva"), self.nieuw("Finn")
        self.recept(eva, "Pannenkoeken")
        s, d = eva.call("POST", "/api/huishouden/link")
        self.assertEqual(s, 200, d)
        self.assertIn("/huishouden/doe-mee/", d["url"])
        token = d["url"].rsplit("/", 1)[1]
        self.assertEqual(d["huishouden"]["link"]["token"], token)
        # Zonder account: je ziet wie je uitnodigt en voor welk huishouden, maar meedoen vraagt een account
        gast = Klant(self.url)
        s, info = gast.call("GET", f"/api/huishouden/doe-mee/{token}")
        self.assertEqual((s, info["naam"], info["van"], info["leden"], info["al_lid"]), (200, "Huishouden van Eva", "Eva", 1, False))
        self.assertEqual(gast.call("POST", f"/api/huishouden/doe-mee/{token}")[0], 401)
        # Finn doet mee met de link
        s, d = finn.call("POST", f"/api/huishouden/doe-mee/{token}")
        self.assertEqual(s, 200, d)
        self.assertEqual([x["naam"] for x in d["huishouden"]["leden"]], ["Eva", "Finn"])
        self.assertTrue(finn.call("GET", f"/api/huishouden/doe-mee/{token}")[1]["al_lid"])
        self.assertEqual([r["title"] for r in finn.call("GET", "/api/library")[1]["huishouden"]["recepten"]], ["Pannenkoeken"])
        # Een nieuwe link maakt de oude ongeldig; intrekken ook
        s, d = finn.call("POST", "/api/huishouden/link")  # elk lid mag uitnodigen
        nieuw_token = d["url"].rsplit("/", 1)[1]
        self.assertEqual(gast.call("GET", f"/api/huishouden/doe-mee/{token}"), (404, {"error": "uitnodiging_verlopen"}))
        self.assertEqual(gast.call("GET", f"/api/huishouden/doe-mee/{nieuw_token}")[0], 200)
        s, d = eva.call("DELETE", "/api/huishouden/link")
        self.assertIsNone(d["huishouden"]["link"])
        self.assertEqual(gast.call("GET", f"/api/huishouden/doe-mee/{nieuw_token}")[0], 404)
        self.assertEqual(gast.call("GET", "/api/huishouden/doe-mee/kort")[0], 404)
        # Een verlopen link werkt niet meer
        s, d = eva.call("POST", "/api/huishouden/link")
        oud = d["url"].rsplit("/", 1)[1]
        with self.app.db.connect() as c:
            c.execute("UPDATE uitnodigingen SET verloopt = 1 WHERE token = ?", (oud,))
        self.assertEqual(gast.call("GET", f"/api/huishouden/doe-mee/{oud}")[0], 404)
        # Zonder het CSRF-teken mag meedoen niet
        import json
        import urllib.request
        req = urllib.request.Request(f"{self.url}/api/huishouden/doe-mee/{nieuw_token}", method="POST", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as c:
            finn.op.open(req, timeout=10)
        self.assertEqual(c.exception.code, 403)
        json.loads(c.exception.read() or b"{}")

    def test_overstappen_verlaten_en_eigenaar(self):
        gijs, hanna, ivo, jet = self.nieuw("Gijs"), self.nieuw("Hanna"), self.nieuw("Ivo"), self.nieuw("Jet")
        # Gijs en Hanna samen; Ivo heeft een eigen huishouden (met Jet)
        token = gijs.call("POST", "/api/huishouden/link")[1]["url"].rsplit("/", 1)[1]
        self.assertEqual(hanna.call("POST", f"/api/huishouden/doe-mee/{token}")[0], 200)
        token_ivo = ivo.call("POST", "/api/huishouden/link")[1]["url"].rsplit("/", 1)[1]
        self.assertEqual(jet.call("POST", f"/api/huishouden/doe-mee/{token_ivo}")[0], 200)
        # Ivo zit al in een huishouden: overstappen moet je bevestigen
        info = ivo.call("GET", f"/api/huishouden/doe-mee/{token}")[1]
        self.assertTrue(info["ander_huishouden"])
        self.assertEqual(ivo.call("POST", f"/api/huishouden/doe-mee/{token}"), (409, {"error": "al_in_huishouden"}))
        s, d = ivo.call("POST", f"/api/huishouden/doe-mee/{token}", {"overstappen": True})
        self.assertEqual(s, 200, d)
        self.assertEqual([x["naam"] for x in d["huishouden"]["leden"]], ["Gijs", "Hanna", "Ivo"])
        # Jet houdt het huishouden van Ivo, en is nu de eigenaar
        d = jet.call("GET", "/api/huishouden")[1]["huishouden"]
        self.assertEqual(([x["naam"] for x in d["leden"]], d["ik_eigenaar"]), (["Jet"], True))
        # De eigenaar (Gijs) stapt eruit: Hanna (het langst lid) wordt eigenaar
        s, d = gijs.call("DELETE", "/api/huishouden/leden/ik")
        self.assertIsNone(d["huishouden"])
        d = hanna.call("GET", "/api/huishouden")[1]["huishouden"]
        self.assertEqual(([x["naam"] for x in d["leden"]], d["ik_eigenaar"]), (["Hanna", "Ivo"], True))
        # Hanna's account weg: Ivo blijft over en wordt eigenaar
        self.assertEqual(hanna.call("DELETE", "/api/me", {"password": "geheim123"})[0], 200)
        d = ivo.call("GET", "/api/huishouden")[1]["huishouden"]
        self.assertEqual(([x["naam"] for x in d["leden"]], d["ik_eigenaar"]), (["Ivo"], True))
        # De laatste die vertrekt: het huishouden verdwijnt, met de uitnodigingen
        ivo.call("POST", "/api/huishouden/uitnodigingen", {"email": jet.email})
        self.assertEqual(len(jet.call("GET", "/api/huishouden")[1]["uitnodigingen"]), 1)
        ivo.call("DELETE", "/api/huishouden/leden/ik")
        self.assertEqual(jet.call("GET", "/api/huishouden")[1]["uitnodigingen"], [])
        with self.app.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM huishoudens h WHERE NOT EXISTS "
                                       "(SELECT 1 FROM huishouden_leden l WHERE l.huishouden_id = h.id)").fetchone()[0], 0)

    def test_uitnodiging_afslaan_en_intrekken(self):
        kim, lot = self.nieuw("Kim"), self.nieuw("Lot")
        d = kim.call("POST", "/api/huishouden/uitnodigingen", {"email": lot.email})[1]
        iid = d["huishouden"]["uitnodigingen"][0]["id"]
        # Intrekken door het huishouden
        d = kim.call("DELETE", f"/api/huishouden/uitnodigingen/{iid}")[1]
        self.assertEqual(d["huishouden"]["uitnodigingen"], [])
        self.assertEqual(lot.call("GET", "/api/huishouden")[1]["uitnodigingen"], [])
        # Afslaan door wie uitgenodigd is
        kim.call("POST", "/api/huishouden/uitnodigingen", {"email": lot.email})
        iid = lot.call("GET", "/api/huishouden")[1]["uitnodigingen"][0]["id"]
        self.assertEqual(kim.call("DELETE", f"/api/uitnodigingen/{iid}")[0], 404)  # niet aan Kim
        self.assertEqual(lot.call("DELETE", f"/api/uitnodigingen/{iid}")[1]["uitnodigingen"], [])
        self.assertEqual(lot.call("POST", f"/api/uitnodigingen/{iid}")[0], 404)
        # Een verlopen uitnodiging staat er niet meer
        kim.call("POST", "/api/huishouden/uitnodigingen", {"email": lot.email})
        with self.app.db.connect() as c:
            c.execute("UPDATE uitnodigingen SET verloopt = 1 WHERE email = ?", (lot.email,))
        self.assertEqual(lot.call("GET", "/api/huishouden")[1]["uitnodigingen"], [])

    def test_vol(self):
        from recipai import db as db_mod
        oud = db_mod.MAX_LEDEN
        db_mod.MAX_LEDEN = 2
        try:
            mo, nina, olaf = self.nieuw("Mo"), self.nieuw("Nina"), self.nieuw("Olaf")
            token = mo.call("POST", "/api/huishouden/link")[1]["url"].rsplit("/", 1)[1]
            self.assertEqual(nina.call("POST", f"/api/huishouden/doe-mee/{token}")[0], 200)
            self.assertEqual(olaf.call("POST", f"/api/huishouden/doe-mee/{token}"), (400, {"error": "huishouden_vol"}))
            self.assertEqual(mo.call("POST", "/api/huishouden/uitnodigingen", {"email": olaf.email})[1]["error"], "huishouden_vol")
        finally:
            db_mod.MAX_LEDEN = oud


    def test_inhoud_die_niemand_las(self):
        """Na een antwoord zonder dat de inhoud gelezen werd (een fout vooraf, of niet nodig), werkt dezelfde
        verbinding nog: het volgende verzoek begint niet midden in de oude inhoud."""
        import http.client
        import json
        poort = self.srv.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", poort, timeout=10)
        kop = {"Content-Type": "application/json", "X-RecipAI": "1"}
        for methode, pad, inhoud in (("POST", "/api/huishouden/uitnodigingen", {"email": "x@voorbeeld.nl"}),  # 401: niet ingelogd
                                     ("POST", "/api/bestaat-niet", {"a": 1}),                                   # 404
                                     ("PATCH", "/api/recipes/abc", {"title": "x" * 5000})):                     # 401
            c.request(methode, pad, body=json.dumps(inhoud), headers=kop)
            r = c.getresponse()
            r.read()
            self.assertIn(r.status, (401, 404))
            c.request("GET", "/api/status")
            r = c.getresponse()
            self.assertEqual((r.status, json.loads(r.read())["ok"]), (200, True))
        c.close()


if __name__ == "__main__":
    unittest.main()
