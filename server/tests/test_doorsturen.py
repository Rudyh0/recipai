"""Als een site RecipAI niet binnenlaat: de kopie uit het Internet Archive (met een nep-archief), en het doorsturen
vanuit je eigen browser (de bladwijzer met een formulier, en de opdracht in het deelmenu van de iPhone met JSON)."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ["RECIPAI_MODELLEN_DOWNLOAD"] = "0"

from recipai import archief, web  # noqa: E402
from test_taalmodel import Omgeving  # noqa: E402

RECEPT = open(os.path.join(os.path.dirname(__file__), "fixtures", "cookies.html"), encoding="utf-8").read()


class NepWereld:
    """Een receptsite die servers weigert (403), en een nep-archief met een kopie van één pagina."""

    def __init__(self):
        self.archief_vragen = []
        nep = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                pad = urlsplit(self.path)
                if pad.path.startswith("/site/"):
                    return self._stuur(403, "<html><title>Access denied</title></html>", "text/html")
                if pad.path.startswith("/pagina/"):  # zo ziet je eigen browser de receptsite
                    return self._stuur(200, RECEPT, "text/html")
                if pad.path == "/wayback/available":
                    url = parse_qs(pad.query).get("url", [""])[0]
                    nep.archief_vragen.append(url)
                    if url.endswith("/site/koekjes") or url.endswith("/site/druk"):
                        snap = {"closest": {"available": True, "status": "200", "timestamp": "20250312104500",
                                            "url": f"http://web.archive.org/web/20250312104500/{url}"}}
                    else:
                        snap = {}
                    return self._stuur(200, json.dumps({"url": url, "archived_snapshots": snap}), "application/json")
                if pad.path == "/cdx/search/cdx":
                    url = parse_qs(pad.query).get("url", [""])[0]
                    nep.archief_vragen.append("cdx:" + url)
                    rijen = [["timestamp", "statuscode"]]
                    if url.endswith("/site/alleen-cdx"):
                        rijen += [["20240101000000", "200"], ["20250605080910", "200"]]
                    if url.endswith("/site/oud-recept"):
                        rijen += [["20250101000000", "200"]]
                    return self._stuur(200, json.dumps(rijen), "application/json")
                if pad.path.startswith("/web/") and pad.path.endswith("/site/druk"):
                    nep.archief_vragen.append("kopie:druk")
                    return self._stuur(429, "Too Many Requests", "text/html")
                if pad.path.startswith("/web/") and pad.path.endswith("/site/druk-kort"):
                    nep.archief_vragen.append("kopie:druk-kort")
                    return self._stuur(429, "Too Many Requests", "text/html", {"Retry-After": "120"})
                if pad.path.startswith("/web/"):
                    nep.archief_vragen.append("kopie:" + pad.path.split("/")[2])
                if pad.path.startswith("/web/") and pad.path.endswith("/site/oud-recept"):
                    if "/2id_/" in pad.path:  # de nieuwste kopie is een cookiemuur, zonder recept
                        self.send_response(302)
                        self.send_header("Location", "/web/20260101000000id_/" + pad.path.split("/", 3)[3])
                        self.end_headers()
                        return None
                    if "/20260101000000id_/" in pad.path:
                        return self._stuur(200, "<html><body>" + "Accepteer onze cookies. " * 40 + "</body></html>", "text/html")
                    if "/20250101000000id_/" in pad.path:
                        return self._stuur(200, RECEPT, "text/html")
                if pad.path.startswith("/web/") and pad.path.endswith("/site/alleen-cdx") and "/20250605080910id_/" in pad.path:
                    return self._stuur(200, RECEPT, "text/html")
                if pad.path.startswith("/web/"):
                    stukken = pad.path.split("/", 3)  # ['', 'web', '<ts>id_', '<url>']
                    doel = stukken[3] if len(stukken) > 3 else ""
                    if doel.endswith("/site/koekjes") and stukken[2].startswith("20250312104500"):
                        return self._stuur(200, RECEPT, "text/html")
                    if doel.endswith("/site/koekjes") and stukken[2].startswith("2id_"):
                        self.send_response(302)
                        self.send_header("Location", f"/web/20250312104500id_/{doel}")
                        self.end_headers()
                        return None
                    return self._stuur(404, "niet in het archief", "text/plain")
                return self._stuur(404, "?", "text/plain")

            def _stuur(self, status, tekst, ctype, kop=None):
                data = tekst.encode("utf-8")
                self.send_response(status)
                for k, v in (kop or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", f"{ctype}; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.basis = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


class Doorsturen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wereld = NepWereld()
        cls.omgeving = Omgeving(RECIPAI_DEV_ALLOW_PRIVATE="1", RECIPAI_LOG="0", RECIPAI_BROWSER_URL=None, RECIPAI_ARCHIEF=None,
                                RECIPAI_ARCHIEF_API=cls.wereld.basis + "/wayback/available",
                                RECIPAI_ARCHIEF_BASIS=cls.wereld.basis)
        cls.omgeving.__enter__()
        cls.map = tempfile.mkdtemp()
        cls.app = web.App(os.path.join(cls.map, "t.db"))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(cls.app))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.wereld.stop()
        cls.omgeving.__exit__()
        shutil.rmtree(cls.map, ignore_errors=True)

    def call(self, method, pad, body=None, kop=None, ruw=None):
        kop = {"Content-Type": "application/json", "X-RecipAI": "1", **(kop or {})}
        data = ruw if ruw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.url + pad, data=data, method=method, headers=kop)

        class GeenDoorverwijzing(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(GeenDoorverwijzing)
        try:
            with opener.open(req, timeout=60) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    # ------------------------------------------------------------------ Internet Archive

    def setUp(self):
        archief._rust_tot = 0.0  # geen rustperiode van een vorige test
        archief._keer, archief._geweigerd_sinds = 0, 0.0
        self.oude_tussentijd = archief.MIN_TUSSENTIJD
        archief.MIN_TUSSENTIJD = 0  # vlot testen; de tussentijd zelf heeft een eigen test
        self.wereld.archief_vragen.clear()

    def tearDown(self):
        archief.MIN_TUSSENTIJD = self.oude_tussentijd

    def test_archief_te_druk(self):
        # Het archief zegt 429: meteen stoppen, een kwartier rust, en de app krijgt het adres van de kopie.
        site = self.wereld.basis + "/site/druk"
        s, _, raw = self.call("POST", "/api/import", {"url": site, "fresh": True})
        d = json.loads(raw)
        self.assertEqual((s, d["error"], d["archief"]), (422, "blocked_by_site", "druk"))
        self.assertTrue(d["archief_url"].endswith("/web/2/" + site), d["archief_url"])  # het archief stuurt door
        self.assertTrue(880 <= d["archief_wacht"] <= 900, d["archief_wacht"])  # geen Retry-After: een kwartier
        self.assertEqual(self.wereld.archief_vragen, ["kopie:druk"])  # één aanvraag, niet opnieuw aangedrongen
        self.assertTrue(archief.druk())
        voor = len(self.wereld.archief_vragen)
        s, _, raw = self.call("POST", "/api/import", {"url": self.wereld.basis + "/site/koekjes", "fresh": True})
        self.assertEqual(json.loads(raw)["archief"], "druk")
        self.assertEqual(len(self.wereld.archief_vragen), voor)  # tijdens de rust: het archief niet lastigvallen

    def test_archief_vraagt_zelf_hoe_lang(self):
        # Met Retry-After: zo lang rust als het archief vraagt (hier twee minuten), en dat hoort de app ook
        s, _, raw = self.call("POST", "/api/import", {"url": self.wereld.basis + "/site/druk-kort", "fresh": True})
        d = json.loads(raw)
        self.assertEqual(d["archief"], "druk")
        self.assertTrue(100 <= d["archief_wacht"] <= 120, d["archief_wacht"])
        for waarde, verwacht in (("120", 120), ("5", 60), ("99999", 7200), ("", 900), ("onzin", 900)):
            fout = archief.FetchError("blocked_by_site", "429")
            fout.retry_after = waarde
            self.assertEqual(archief._rust_na(fout), verwacht, waarde)
        fout.retry_after = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() + 600))
        self.assertTrue(590 <= archief._rust_na(fout) <= 600)

    def test_archief_blijft_weigeren(self):
        # Weigert het archief na de rust opnieuw, dan rust RecipAI langer (kwartier, half uur, uur) en zegt sinds wanneer
        site = self.wereld.basis + "/site/druk"
        begin = time.time()
        wachten = []
        for _ in range(3):
            s, _, raw = self.call("POST", "/api/import", {"url": site, "fresh": True})
            d = json.loads(raw)
            self.assertEqual(d["archief"], "druk")
            wachten.append(round(d["archief_wacht"] / 60))
            self.assertTrue(begin - 1 <= d["archief_sinds"] <= begin + 5, d["archief_sinds"])  # sinds de eerste keer
            archief._rust_tot = 0.0  # de rust is voorbij
        self.assertEqual(wachten, [15, 30, 60])
        # Lukt het daarna weer, dan begint het opnieuw
        s, _, raw = self.call("POST", "/api/import", {"url": self.wereld.basis + "/site/koekjes", "fresh": True})
        self.assertEqual(s, 200, raw)
        self.assertEqual((archief._keer, archief.geweigerd_sinds()), (0, 0.0))

    def test_een_aanvraag_is_genoeg(self):
        # Meestal stuurt het archief meteen door naar de nieuwste kopie: geen zoekdienst en geen lijst nodig
        s, _, raw = self.call("POST", "/api/import", {"url": self.wereld.basis + "/site/koekjes", "fresh": True})
        self.assertEqual(s, 200, raw)
        self.assertEqual(self.wereld.archief_vragen, ["kopie:2id_", "kopie:20250312104500id_"])  # de doorverwijzing telt mee

    def test_nieuwste_kopie_zonder_recept(self):
        # De nieuwste kopie is een cookiemuur: dan de nieuwste kopie die wel goed was, uit de lijst van het archief
        site = self.wereld.basis + "/site/oud-recept"
        s, _, raw = self.call("POST", "/api/import", {"url": site, "fresh": True})
        self.assertEqual(s, 200, raw)
        self.assertEqual(json.loads(raw)["recipe"]["via"], "archief:2025-01-01")
        self.assertEqual(self.wereld.archief_vragen,
                         ["kopie:2id_", "kopie:20260101000000id_", "cdx:" + site, "kopie:20250101000000id_"])

    def test_tijd_tussen_aanvragen(self):
        # Nooit een salvo: tussen twee aanvragen bij het archief zit steeds even tijd
        archief.MIN_TUSSENTIJD = 0.4
        begin = time.time()
        archief.haal(self.wereld.basis + "/site/alleen-cdx")  # nieuwste (404), lijst, kopie: drie aanvragen
        self.assertGreaterEqual(time.time() - begin, 0.8)

    def test_kopie_uit_je_eigen_browser(self):
        # De app wees de kopie aan; je opent hem zelf en stuurt hem door: dan telt het oorspronkelijke adres.
        kopie = "https://web.archive.org/web/20250312104500/https://www.voorbeeld.nl/koekjes"
        s, _, raw = self.call("POST", "/api/import-html", {"url": kopie, "html": RECEPT})
        r = json.loads(raw)["recipe"]
        self.assertEqual((r["source_url"], r["via"]), ("https://www.voorbeeld.nl/koekjes", "archief:2025-03-12"))

    def test_kopie_uit_het_archief(self):
        site = self.wereld.basis + "/site/koekjes"
        s, _, raw = self.call("POST", "/api/import", {"url": site, "fresh": True})
        self.assertEqual(s, 200, raw)
        r = json.loads(raw)["recipe"]
        self.assertEqual(r["title"], "The Best Chewy Chocolate Chip Cookies")
        self.assertEqual(r["via"], "archief:2025-03-12")
        self.assertEqual(r["source_url"], site)  # de oorspronkelijke pagina, niet het archief
        # daarna uit de cache, met dezelfde herkomst
        s, _, raw = self.call("POST", "/api/import", {"url": site})
        self.assertEqual(json.loads(raw)["recipe"]["via"], "archief:2025-03-12")

    def test_niet_in_het_archief(self):
        site = self.wereld.basis + "/site/onbekend"
        s, _, raw = self.call("POST", "/api/import", {"url": site, "fresh": True})
        self.assertEqual(s, 422)
        d = json.loads(raw)
        self.assertEqual(d["error"], "blocked_by_site")
        self.assertTrue(d["archief"])
        self.assertFalse(d["browser"])  # geen browserhulp in deze test

    def test_archief_uit(self):
        with Omgeving(RECIPAI_ARCHIEF="uit"):
            s, _, raw = self.call("POST", "/api/import", {"url": self.wereld.basis + "/site/koekjes", "fresh": True})
        d = json.loads(raw)
        self.assertEqual((s, d["error"], d["archief"]), (422, "blocked_by_site", False))

    def test_archief_via_cdx(self):
        # Het archief stuurt niet door naar een kopie; de lijst met kopieën (CDX) kent er wel een.
        html_text, ts, _ = archief.haal(self.wereld.basis + "/site/alleen-cdx")
        self.assertEqual(ts, "20250605080910")  # de nieuwste
        self.assertIn("Chewy Chocolate Chip", html_text)

    def test_archief_zonder_zoekdienst(self):
        # De zoekdienst van het archief (archive.org/wayback/available) is niet nodig: het archief stuurt zelf door.
        with Omgeving(RECIPAI_ARCHIEF_API=self.wereld.basis + "/bestaat-niet"):
            html_text, ts, archief_url = archief.haal(self.wereld.basis + "/site/koekjes")
        self.assertEqual(ts, "20250312104500")
        self.assertIn("Chewy Chocolate Chip", html_text)
        self.assertTrue(archief_url.endswith("/web/20250312104500/" + self.wereld.basis + "/site/koekjes"))

    # ------------------------------------------------------------------ doorsturen vanuit je eigen browser

    def test_bladwijzer_formulier(self):
        body = urlencode({"url": "https://www.voorbeeld.nl/koekjes", "html": RECEPT}).encode()
        s, h, _ = self.call("POST", "/api/ontvang", ruw=body,
                            kop={"Content-Type": "application/x-www-form-urlencoded", "X-RecipAI": "", "Origin": "https://www.voorbeeld.nl"})
        self.assertEqual(s, 303)
        waar = h["Location"]
        self.assertTrue(waar.startswith("/import?pagina="), waar)
        code = waar.split("=", 1)[1]
        s, _, raw = self.call("POST", "/api/import-pagina", {"pagina": code})
        self.assertEqual(s, 200, raw)
        r = json.loads(raw)["recipe"]
        self.assertEqual((r["title"], r["via"], r["source_url"]),
                         ("The Best Chewy Chocolate Chip Cookies", "eigen-browser", "https://www.voorbeeld.nl/koekjes"))
        s, _, raw = self.call("POST", "/api/import-pagina", {"pagina": code})  # werkt maar één keer
        self.assertEqual((s, json.loads(raw)["error"]), (410, "page_expired"))

    def test_iphone_opdracht(self):
        # De opdracht "Naar RecipAI" stuurt het resultaat van het JavaScript (een JSON-tekst) als bestand.
        js_resultaat = json.dumps({"url": "https://www.voorbeeld.nl/koekjes", "html": RECEPT})
        for ctype, data in (("text/plain", js_resultaat), ("application/octet-stream", js_resultaat),
                            ("application/json", json.dumps(js_resultaat))):  # ook als JSON-tekst in JSON
            s, h, raw = self.call("POST", "/api/ontvang", ruw=data.encode(),
                                  kop={"Content-Type": ctype, "X-RecipAI": "", "Host": "recipai.voorbeeld.nl", "X-Forwarded-Proto": "https"})
            self.assertEqual(s, 200)
            open_url = raw.decode()
            self.assertTrue(open_url.startswith("https://recipai.voorbeeld.nl/import?pagina="), open_url)
            s, _, raw = self.call("POST", "/api/import-pagina", {"pagina": open_url.split("=", 1)[1]})
            self.assertEqual(json.loads(raw)["recipe"]["title"], "The Best Chewy Chocolate Chip Cookies")

    def test_opdracht_zonder_pagina(self):
        s, _, raw = self.call("POST", "/api/ontvang", ruw=b"{}", kop={"Content-Type": "text/plain", "Host": "recipai.voorbeeld.nl"})
        self.assertEqual(s, 200)
        self.assertTrue(raw.decode().endswith("/import?fout=no_recipe"))
        s, _, raw = self.call("POST", "/api/ontvang", ruw=b"x", kop={"Content-Type": "text/plain", "Host": "kwaad.nl/pad?x="})
        self.assertIn(b"://localhost/import?fout=", raw)  # een rare Host wordt niet overgenomen

    def test_import_html_vraagt_csrf(self):
        s, _, raw = self.call("POST", "/api/import-html", {"url": "https://www.voorbeeld.nl/x", "html": RECEPT}, kop={"X-RecipAI": ""})
        self.assertEqual(s, 403)
        s, _, raw = self.call("POST", "/api/import-html", {"url": "https://www.voorbeeld.nl/x", "html": RECEPT})
        self.assertEqual((s, json.loads(raw)["recipe"]["via"]), (200, "eigen-browser"))


if __name__ == "__main__":
    unittest.main()
