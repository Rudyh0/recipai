"""De app in een echte browser (Playwright + Chromium): eerst de snelle vertaling en daarna de verfijnde van het
taalmodel, en de live editor (titel, regels, Enter, weghalen, plakken, slepen, porties, opslaan en annuleren).
Zonder Playwright worden deze tests overgeslagen, behalve als RECIPAI_UI_VERPLICHT=1."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ["RECIPAI_MODELLEN_DOWNLOAD"] = "0"

try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT = True
except ImportError:
    PLAYWRIGHT = False
if os.environ.get("RECIPAI_UI_VERPLICHT") == "1" and not PLAYWRIGHT:
    raise RuntimeError("De app moet hier in een browser getest worden, maar Playwright ontbreekt.")

from recipai import translate as T  # noqa: E402
from recipai import web  # noqa: E402
from test_doorsturen import NepWereld  # noqa: E402
from test_taalmodel import NepLlama, NepSnel, Omgeving  # noqa: E402

WEB = os.path.join(os.path.dirname(__file__), "..", "..", "web")
FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


class StilleBestanden(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@unittest.skipUnless(PLAYWRIGHT, "Playwright ontbreekt")
class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wereld = NepWereld()
        cls.omgeving = Omgeving(RECIPAI_DEV_ALLOW_PRIVATE="1", RECIPAI_LOG="0", RECIPAI_TRANSLATE=None, RECIPAI_BROWSER_URL=None,
                                RECIPAI_ARCHIEF_API=cls.wereld.basis + "/wayback/available", RECIPAI_ARCHIEF_BASIS=cls.wereld.basis)
        cls.omgeving.__enter__()
        cls.llama = NepLlama(woorden=True)
        cls.llama.vertraging = 1.5
        cls.oud_vertaler = T.VERTALER
        T.VERTALER = NepSnel()
        cls.map = tempfile.mkdtemp()
        cls.app = web.App(os.path.join(cls.map, "t.db"), WEB)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(cls.app))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0), partial(StilleBestanden, directory=FIXTURES))
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.recept_url = f"http://127.0.0.1:{cls.site.server_address[1]}/cookies.html"
        cls.pw = sync_playwright().start()
        opties = {"args": ["--no-sandbox"]}
        if os.environ.get("RECIPAI_CHROME"):
            opties["executable_path"] = os.environ["RECIPAI_CHROME"]
        cls.browser = cls.pw.chromium.launch(**opties)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        for s in (cls.srv, cls.site):
            s.shutdown()
            s.server_close()
        cls.llama.stop()
        cls.wereld.stop()
        T.VERTALER = cls.oud_vertaler
        cls.omgeving.__exit__()
        shutil.rmtree(cls.map, ignore_errors=True)

    def pagina(self, **opties):
        ctx = self.browser.new_context(locale="nl-NL", **opties)
        pg = ctx.new_page()
        self.fouten = []
        pg.on("pageerror", lambda e: self.fouten.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        self.addCleanup(ctx.close)
        return pg

    def api(self, pg, method, pad, body=None):
        return pg.evaluate("""async ([m, p, b]) => { const r = await fetch('/api/' + p, {method: m,
            headers: {'Content-Type': 'application/json', 'X-RecipAI': '1'}, body: b === null ? undefined : JSON.stringify(b)});
            return await r.json(); }""", [method, pad, body])

    def account(self, pg):
        pg.goto(self.url + "/")
        self.api(pg, "POST", "register", {"email": f"ui{time.time_ns()}@voorbeeld.nl", "password": "geheim123"})

    def test_snel_dan_verfijnd(self):
        with Omgeving(RECIPAI_TAALMODEL_URL=self.llama.url, RECIPAI_TAALMODEL_NAAM="nep"):
            pg = self.pagina(viewport={"width": 1280, "height": 900})
            pg.goto(f"{self.url}/import?url={self.recept_url}")
            pg.wait_for_selector("h1.recipe-title")
            pg.wait_for_selector(".translated-note .refining", timeout=20000)  # eerst de snelle vertaling
            self.assertTrue(pg.locator("h1.recipe-title").inner_text().startswith("snel "))
            pg.wait_for_selector(".translated-note:not(:has(.refining))", timeout=30000)
            titel = pg.locator("h1.recipe-title").inner_text()
            self.assertTrue(titel.startswith("NL: "), titel)  # de verfijnde (van het nep-taalmodel)
            stappen = pg.locator(".step-list li p").all_inner_texts()
            self.assertTrue(stappen[0].startswith("NL: "), stappen)
            self.assertRegex(stappen[0], r"350 ?°F|180 ?°C")  # de maat kwam als code terug (en de app rekent hem om)
            self.assertEqual(self.fouten, [])

    def test_live_editor(self):
        pg = self.pagina(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        self.account(pg)
        imp = self.api(pg, "POST", "import", {"url": self.recept_url})
        imp["recipe"]["lang"] = "nl"  # niet automatisch vertalen: zo zie je wat er opgeslagen staat
        rid = self.api(pg, "POST", "recipes", {"recipe": imp["recipe"]})["id"]
        pg.goto(f"{self.url}/recipe/{rid}")
        pg.wait_for_selector("h1.recipe-title")
        pg.click(".tool-edit")
        pg.wait_for_selector(".live-edit")

        pg.click(".live-edit h1.ed-field")
        pg.keyboard.press("Control+A")
        pg.keyboard.type("Oma's koekjes")
        regel = pg.locator(".ing-groups .ed-row .ed-text").nth(1)  # "1 teaspoon baking soda"
        regel.click()
        pg.keyboard.press("Control+A")
        pg.keyboard.type("2 tl zuiveringszout")
        pg.keyboard.press("Enter")
        pg.keyboard.type("1 snufje kaneel")
        pg.locator(".step-groups .ed-row .ed-del").last.click()  # laatste stap weg
        pg.locator(".step-groups .ed-add").first.click()
        pg.evaluate("""() => { const el = document.activeElement; const dt = new DataTransfer();
            dt.setData('text/plain', '1. Laat afkoelen.\\n2. Bestrooi met poedersuiker.');
            el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }""")
        # slepen: de eerste stap onder de tweede zetten (met de "vinger" aan het handvat)
        eerste, tweede = pg.locator(".step-groups .ed-row").nth(0), pg.locator(".step-groups .ed-row").nth(1)
        eerste.scroll_into_view_if_needed()
        a, b = eerste.locator(".ed-handle").bounding_box(), tweede.bounding_box()
        pg.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(a["x"] + 5, b["y"] + b["height"] * 0.8, steps=8)
        pg.mouse.up()
        pg.locator(".live-edit .ed-num").first.fill("12")
        pg.click(".ed-bar .btn-light")
        pg.wait_for_selector("article.recipe:not(.live-edit)")

        r = self.api(pg, "GET", f"recipes/{rid}")["recipe"]
        self.assertEqual(r["title"], "Oma's koekjes")
        items = r["ingredient_groups"][0]["items"]
        self.assertEqual(items[:4], ["2 1/4 cups (281g) all-purpose flour", "2 tl zuiveringszout", "1 snufje kaneel",
                                     "1 1/2 teaspoons cornstarch"])  # niet aangeraakt: precies zoals het was
        stappen = r["instruction_groups"][0]["steps"]
        self.assertEqual(len(stappen), 6)
        self.assertTrue(stappen[0].startswith("Whisk the flour"), stappen[0])  # versleept
        self.assertTrue(stappen[1].startswith("Preheat oven"), stappen[1])
        self.assertEqual(stappen[-2:], ["Laat afkoelen.", "Bestrooi met poedersuiker."])
        self.assertEqual(r["servings"], 12)
        self.assertEqual(r["ingredient_groups"][1], {"name": "For topping", "items": ["flaky sea salt"]})

        # Annuleren met wijzigingen: na bevestigen blijft het recept zoals het was
        pg.click(".tool-edit")
        pg.wait_for_selector(".live-edit")
        pg.click(".live-edit h1.ed-field")
        pg.keyboard.type(" (weg)")
        pg.click(".ed-bar .btn-ghost")
        pg.wait_for_selector("article.recipe:not(.live-edit)")
        self.assertEqual(self.api(pg, "GET", f"recipes/{rid}")["recipe"]["title"], "Oma's koekjes")
        self.assertEqual(pg.locator("h1.recipe-title").inner_text(), "Oma's koekjes")
        self.assertEqual(self.fouten, [])

    def test_doorsturen_met_de_bladwijzer(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        pg.goto(f"{self.url}/import?url={self.wereld.basis}/site/onbekend")
        pg.wait_for_selector(".err-title", timeout=60000)
        melding = pg.locator(".assistant-msg p").nth(1).inner_text()
        self.assertIn("Internet Archive", melding)
        pg.get_by_role("button", name="Doorsturen vanuit je browser").click()
        pg.wait_for_selector(".forward-modal a.bookmarklet")
        code = pg.locator(".forward-modal a.bookmarklet").get_attribute("href")
        self.assertTrue(code.startswith("javascript:"))
        self.assertIn("Opdrachten", pg.locator(".forward-modal").inner_text())  # en de uitleg voor de iPhone
        # Op de receptsite zelf (zoals je eigen browser hem ziet) op de bladwijzer klikken:
        site = pg.context.new_page()
        site.goto(f"{self.wereld.basis}/pagina/koekjes")
        with pg.context.expect_page() as nieuw:
            site.evaluate(code[len("javascript:"):])
        app = nieuw.value
        app.wait_for_selector("h1.recipe-title", timeout=30000)
        self.assertIn("Chocolate Chip", app.locator("h1.recipe-title").inner_text())
        self.assertEqual(self.fouten, [])

    def test_doorsturen_met_de_iphone_opdracht(self):
        # Zo doet de opdracht "Naar RecipAI" het: JSON als bestand naar /api/ontvang, dan het antwoord openen.
        import urllib.request
        data = json.dumps({"url": f"{self.wereld.basis}/pagina/koekjes",
                           "html": open(os.path.join(FIXTURES, "cookies.html"), encoding="utf-8").read()}).encode()
        req = urllib.request.Request(self.url + "/api/ontvang", data=data, method="POST", headers={"Content-Type": "text/plain"})
        with urllib.request.urlopen(req, timeout=20) as r:
            open_url = r.read().decode()
        self.assertTrue(open_url.startswith(self.url + "/import?pagina="), open_url)
        pg = self.pagina(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg.goto(open_url)
        pg.wait_for_selector("h1.recipe-title", timeout=30000)
        self.assertIn("Chocolate Chip", pg.locator("h1.recipe-title").inner_text())
        self.assertEqual(self.fouten, [])

    def test_kopie_uit_het_archief(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        pg.goto(f"{self.url}/import?url={self.wereld.basis}/site/koekjes")
        pg.wait_for_selector("h1.recipe-title", timeout=60000)
        self.assertIn("Internet Archive", pg.locator(".recipe").inner_text())
        self.assertIn("12 maart 2025", pg.locator(".recipe").inner_text())
        self.assertEqual(self.fouten, [])

    def test_bewerken_zonder_account(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        pg.goto(f"{self.url}/import?url={self.recept_url}")
        pg.wait_for_selector("h1.recipe-title")
        pg.wait_for_selector(".tool-edit")
        pg.click(".tool-edit")
        pg.wait_for_selector(".live-edit")
        pg.locator(".step-groups .ed-row .ed-text").first.click()
        pg.keyboard.press("End")
        pg.keyboard.type(" Extra stap erbij.")
        pg.click(".ed-bar .btn-light")  # "Klaar": alleen in deze weergave
        pg.wait_for_selector("article.recipe:not(.live-edit)")
        self.assertIn("Extra stap erbij.", pg.locator(".step-list li p").first.inner_text())
        self.assertEqual(self.fouten, [])


if __name__ == "__main__":
    unittest.main()
