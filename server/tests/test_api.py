"""End-to-end test van de API. Draai een server op RECIPAI_TEST_URL (standaard http://127.0.0.1:8800)
met RECIPAI_DEV_ALLOW_PRIVATE=1, en een map met testpagina's op RECIPAI_TEST_SITE."""
import http.cookiejar, json, os, sys, time, unittest, urllib.request, urllib.error

BASE = os.environ.get("RECIPAI_TEST_URL", "http://127.0.0.1:8800")
SITE = os.environ.get("RECIPAI_TEST_SITE", "http://127.0.0.1:8801")

class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
    def call(self, method, path, body=None, headers=None, csrf=True):
        h = {"Content-Type": "application/json"}
        if csrf: h["X-RecipAI"] = "1"
        h.update(headers or {})
        req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
        try:
            with self.op.open(req) as r:
                raw = r.read().decode(); ct = r.headers.get("Content-Type", "")
                return r.status, (json.loads(raw) if "json" in ct else raw)
        except urllib.error.HTTPError as e:
            raw = e.read().decode(); ct = e.headers.get("Content-Type", "")
            return e.code, (json.loads(raw) if "json" in ct else raw)

EMAIL = f"test{int(time.time()*1000)}@voorbeeld.nl"

def form_post(path, velden, headers=None):
    """Een gewoon formulier (zoals de bladwijzer vanaf een receptsite verstuurt), zonder doorverwijzingen te volgen."""
    import http.client, urllib.parse
    u = urllib.parse.urlsplit(BASE)
    c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=30)
    body = urllib.parse.urlencode(velden).encode()
    c.request("POST", path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
    r = c.getresponse(); r.read(); c.close()
    return r.status, r.getheader("Location") or ""

class T(unittest.TestCase):
    def test_pagina_uit_browser(self):
        """Sites die RecipAI niet binnenlaten: de browser van de gebruiker stuurt de pagina zelf door."""
        a = Client()
        html = open(os.path.join(os.path.dirname(__file__), "fixtures", "cookies.html"), encoding="utf-8").read()
        s, waar = form_post("/api/ontvang", {"url": "https://receptensite.example/koekjes", "html": html},
                            headers={"Origin": "https://receptensite.example"})
        self.assertEqual(s, 303); self.assertTrue(waar.startswith("/import?pagina="), waar)
        code = waar.split("=", 1)[1]
        s, d = a.call("POST", "/api/import-pagina", {"pagina": code}); self.assertEqual(s, 200, d)
        self.assertEqual(d["recipe"]["title"], "The Best Chewy Chocolate Chip Cookies")
        self.assertEqual(d["recipe"]["source_url"], "https://receptensite.example/koekjes")
        s, d = a.call("POST", "/api/import-pagina", {"pagina": code}); self.assertEqual((s, d["error"]), (410, "page_expired"))  # maar één keer
        s, waar = form_post("/api/ontvang", {"url": "https://x.example/", "html": "te kort"})
        self.assertEqual((s, waar), (303, "/import?fout=no_recipe"))
        # Reserveroute via de app zelf: gewone API met CSRF-kopregel
        s, d = a.call("POST", "/api/import-html", {"url": "javascript:alert(1)", "html": html}); self.assertEqual(s, 200, d)
        self.assertEqual(d["recipe"]["source_url"], "")
        s, d = a.call("POST", "/api/import-html", {"url": "", "html": html}, csrf=False); self.assertEqual(s, 403)

    def test_flow(self):
        a, b = Client(), Client()
        s, d = a.call("GET", "/api/me"); self.assertEqual((s, d["user"]), (200, None))
        # import zonder account
        s, d = a.call("POST", "/api/import", {"url": SITE + "/cookies.html"}); self.assertEqual(s, 200, d)
        rec = d["recipe"]; self.assertEqual(rec["title"], "The Best Chewy Chocolate Chip Cookies"); self.assertEqual(rec["servings"], 24)
        self.assertEqual(rec["source_name"], "Sally's Baking Blog")
        s, d = a.call("POST", "/api/import", {"url": SITE + "/cookies.html"}); self.assertTrue(d.get("cached"))
        s, d = a.call("POST", "/api/import", {"url": SITE + "/geen.html"}); self.assertEqual((s, d["error"]), (422, "not_found"))
        s, d = a.call("POST", "/api/import", {"url": "javascript:alert(1)"}); self.assertEqual(d["error"], "invalid_url")
        # opslaan zonder account mag niet
        s, d = a.call("POST", "/api/recipes", {"recipe": rec}); self.assertEqual((s, d["error"]), (401, "login_required"))
        # CSRF: zonder eigen header, of met vreemde Origin
        s, d = a.call("POST", "/api/register", {"email": EMAIL, "password": "geheim123"}, csrf=False); self.assertEqual(s, 403)
        s, d = a.call("POST", "/api/register", {"email": EMAIL, "password": "geheim123"}, headers={"Origin": "https://kwaad.example"}); self.assertEqual(s, 403)
        # registreren
        s, d = a.call("POST", "/api/register", {"email": EMAIL, "password": "kort"}); self.assertEqual(d["error"], "password_short")
        s, d = a.call("POST", "/api/register", {"email": EMAIL, "password": "geheim123", "name": "Rudy", "units": "us"}); self.assertEqual(s, 200, d)
        self.assertEqual(d["user"]["units"], "us")
        s, d = b.call("POST", "/api/register", {"email": EMAIL.upper(), "password": "geheim123"}); self.assertEqual(d["error"], "email_taken")
        # opslaan, map, verplaatsen
        s, d = a.call("POST", "/api/recipes", {"recipe": {**rec, "evil": "<script>", "title": "  Koekjes <b>!</b> "}}); self.assertEqual(s, 200, d)
        rid = d["id"]; self.assertEqual(d["recipe"]["title"], "Koekjes !"); self.assertNotIn("evil", d["recipe"])
        s, d = a.call("POST", "/api/folders", {"name": "Bakken"}); fid = d["folder"]["id"]
        s, d = a.call("PATCH", f"/api/recipes/{rid}", {"folder_id": fid}); self.assertEqual(d["folder_id"], fid)
        s, d = a.call("GET", "/api/library"); self.assertEqual(len(d["recipes"]), 1); self.assertEqual(d["folders"][0]["name"], "Bakken")
        s, d = a.call("PATCH", f"/api/recipes/{rid}", {"title": "Beste koekjes"}); self.assertEqual(d["recipe"]["title"], "Beste koekjes")
        # een ander mag er niet bij
        s, d = b.call("POST", "/api/login", {"email": EMAIL, "password": "fout-wachtwoord"}); self.assertEqual(d["error"], "login_failed")
        s, d = b.call("POST", "/api/register", {"email": "b" + EMAIL, "password": "geheim123"})
        s, d = b.call("GET", f"/api/recipes/{rid}"); self.assertEqual(s, 404)
        s, d = b.call("PATCH", f"/api/recipes/{rid}", {"folder_id": None}); self.assertEqual(s, 404)
        s, d = b.call("POST", "/api/recipes", {"recipe": rec, "folder_id": fid}); self.assertEqual(s, 200)
        s, d2 = b.call("GET", f"/api/recipes/{d['id']}"); self.assertIsNone(d2["folder_id"])
        s, d = b.call("PATCH", f"/api/folders/{fid}", {"name": "van mij"}); self.assertEqual(s, 404)
        s, d = b.call("DELETE", f"/api/folders/{fid}"); self.assertEqual(s, 404)
        # delen
        s, d = a.call("POST", f"/api/recipes/{rid}/share"); tok = d["token"]; self.assertIn("/r/" + tok, d["url"])
        s, d = a.call("POST", f"/api/recipes/{rid}/share"); self.assertEqual(d["token"], tok)
        s, page = Client().call("GET", "/r/" + tok); self.assertEqual(s, 200)
        self.assertIn('<meta property="og:title" content="Beste koekjes">', page)
        self.assertIn(SITE + "/cookies.jpg", page)
        self.assertNotIn("</script><", page.split('id="recipe-data">')[1].split("</script>")[0])
        s, d = Client().call("GET", "/api/shared/" + tok); self.assertEqual(d["recipe"]["title"], "Beste koekjes")
        s, d = a.call("DELETE", f"/api/recipes/{rid}/share"); s, page = Client().call("GET", "/r/" + tok); self.assertEqual(s, 404)
        # delen zonder account (momentopname) met lastige tekens
        s, d = Client().call("POST", "/api/share", {"recipe": {**rec, "title": "</script><script>alert(1)</script>"}}); self.assertEqual(s, 200)
        s, page = Client().call("GET", "/r/" + d["token"]); self.assertNotIn("<script>alert(1)", page)
        # map verwijderen met recepten
        s, d = a.call("DELETE", f"/api/folders/{fid}?recepten=1"); self.assertEqual(s, 200)
        s, d = a.call("GET", "/api/library"); self.assertEqual(d["recipes"], [])
        # tekst plakken
        s, d = a.call("POST", "/api/import-text", {"text": "Pannenkoeken\nIngrediënten\n250 g bloem\n2 eieren\n500 ml melk\nBereiding\nMeng alles goed door elkaar.\nBak de pannenkoeken."})
        self.assertEqual(d["recipe"]["title"], "Pannenkoeken")
        # wachtwoord wijzigen, uitloggen, inloggen
        s, d = a.call("POST", "/api/me/password", {"old": "geheim123", "new": "nieuwgeheim1"}); self.assertEqual(s, 200)
        s, d = a.call("POST", "/api/logout"); s, d = a.call("GET", "/api/me"); self.assertIsNone(d["user"])
        s, d = a.call("POST", "/api/login", {"email": EMAIL, "password": "nieuwgeheim1"}); self.assertEqual(s, 200)
        s, d = a.call("PATCH", "/api/me", {"lang": "en", "theme": "light", "units": "zzz"}); self.assertEqual((d["user"]["lang"], d["user"]["units"]), ("en", "us"))
        s, d = a.call("DELETE", "/api/me", {"password": "nieuwgeheim1"}); self.assertEqual(s, 200)
        s, d = a.call("POST", "/api/login", {"email": EMAIL, "password": "nieuwgeheim1"}); self.assertEqual(s, 401)

if __name__ == "__main__":
    unittest.main()
