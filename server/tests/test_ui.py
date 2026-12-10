"""De app in een echte browser (Playwright + Chromium): eerst de snelle vertaling en daarna de verfijnde van het
taalmodel, en de live editor (titel, regels, Enter, weghalen, plakken, slepen, porties, opslaan en annuleren).
Zonder Playwright worden deze tests overgeslagen, behalve als RECIPAI_UI_VERPLICHT=1."""
import json
import os
import re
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
import test_bestanden  # noqa: E402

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
        # Elke test maakt een eigen account; de grens van vijf per uur per adres is voor echte bezoekers.
        cls.oude_grens = web.LIMITS["register"]
        web.LIMITS["register"] = (1000, 3600)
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
        web.LIMITS["register"] = cls.oude_grens
        cls.omgeving.__exit__()
        shutil.rmtree(cls.map, ignore_errors=True)

    def pagina(self, **opties):
        ctx = self.browser.new_context(locale="nl-NL", **opties)
        pg = ctx.new_page()
        self.fouten = []
        pg.on("pageerror", lambda e: self.fouten.append(str(e)))
        # Iets dat de Content-Security-Policy tegenhoudt (zoals nginx die meestuurt), is ook een fout.
        pg.on("console", lambda m: self.fouten.append(m.text)
              if m.type == "error" and "Content Security Policy" in m.text else None)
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
        # Bereiden in uren: 1,5 uur wordt netjes 1 uur 30 min; de pijltjes gaan per vijf minuten
        bereiden = pg.locator(".live-edit .ed-meta .duur").nth(1)
        bereiden.locator(".duur-m").fill("")
        bereiden.locator(".duur-u").fill("1,5")
        bereiden.locator(".duur-m").click()
        self.assertEqual([bereiden.locator(".duur-u").input_value(), bereiden.locator(".duur-m").input_value()], ["1", "30"])
        bereiden.locator(".duur-m").press("ArrowUp")
        self.assertEqual(bereiden.locator(".duur-m").input_value(), "35")
        bereiden.locator(".duur-m").press("ArrowDown")
        pg.click(".ed-bar .btn-light")
        pg.wait_for_selector("article.recipe:not(.live-edit)")
        tijden = pg.locator(".meta-times").inner_text()
        self.assertIn("1 u 30 min", tijden)  # bereiden
        self.assertIn("1 u 45 min", tijden)  # totaal: 15 + 90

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
        self.assertEqual((r["prep_min"], r["cook_min"], r["total_min"]), (15, 90, 105))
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


    def test_zelf_een_recept_met_uren(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        pg.goto(self.url + "/create")
        pg.wait_for_selector("form.editor")
        pg.fill("form.editor input.big", "Stoofvlees")
        pg.fill("form.editor textarea.mono", "1 kg runderlappen\n2 uien")
        pg.locator("form.editor textarea").nth(2).fill("Laat 3 uur zachtjes stoven.")
        tijden = pg.locator("form.editor .duur")
        tijden.nth(0).locator(".duur-m").fill("20")
        tijden.nth(1).locator(".duur-u").fill("3")
        tijden.nth(1).locator(".duur-m").fill("90")  # 3 uur en 90 minuten = 4 uur 30 min
        tijden.nth(1).locator(".duur-u").click()
        self.assertEqual([tijden.nth(1).locator(".duur-u").input_value(), tijden.nth(1).locator(".duur-m").input_value()],
                         ["4", "30"])
        tijden.nth(0).locator(".duur-u").fill("abc")  # geen tijd: rood, en telt niet mee
        tijden.nth(0).locator(".duur-m").click()
        self.assertEqual(tijden.nth(0).locator(".duur-u").get_attribute("aria-invalid"), "true")
        tijden.nth(0).locator(".duur-u").fill("")
        pg.click("form.editor button[type=submit]")
        pg.wait_for_url(re.compile(r"/recipe/"))
        pg.wait_for_selector("h1.recipe-title")
        rid = pg.url.rsplit("/", 1)[1]
        r = self.api(pg, "GET", f"recipes/{rid}")["recipe"]
        self.assertEqual((r["prep_min"], r["cook_min"], r["total_min"]), (20, 270, 290))
        self.assertIn("4 u 30 min", pg.locator(".meta-times").inner_text())
        # en opnieuw openen: de tijd staat weer in uren en minuten
        pg.goto(f"{self.url}/recipe/{rid}")
        pg.wait_for_selector(".tool-edit")
        pg.click(".tool-edit")
        pg.wait_for_selector(".live-edit")
        bereiden = pg.locator(".live-edit .ed-meta .duur").nth(1)
        self.assertEqual([bereiden.locator(".duur-u").input_value(), bereiden.locator(".duur-m").input_value()], ["4", "30"])
        self.assertEqual(self.fouten, [])

    # ------------------------------------------------------------------ update 2: diner, zoeken, foto's

    def recept(self, pg, titel, items, stappen=("Doen.",), **extra):
        r = {"title": titel, "servings": extra.pop("servings", 4), "lang": "nl", "ingredient_groups": [{"name": "", "items": list(items)}],
             "instruction_groups": [{"name": "", "steps": list(stappen)}], **extra}
        return self.api(pg, "POST", "recipes", {"recipe": r})["id"]

    def plak(self, pg, selector, tekst):
        pg.eval_on_selector(selector, """(el, t) => { const dt = new DataTransfer(); dt.setData('text/plain', t);
            el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }""", tekst)

    def test_dinermodus(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        self.recept(pg, "Tiramisu", ["4 eieren", "500 g mascarpone", "100 g suiker"], servings=6)
        pg.goto(self.url + "/")
        pg.click(".modus button:has-text('Diner')")
        pg.wait_for_url("**/diner")
        self.assertEqual(pg.locator(".gang-naam").evaluate_all("els => els.map((e) => e.value)"), ["Voorgerecht", "Hoofdgerecht", "Nagerecht"])
        # Voorgerecht: een recept als tekst geplakt
        self.plak(pg, ".gang:nth-child(1) .gang-invoer", "Bruschetta\n\nIngrediënten\n6 tomaten\n2 teentjes knoflook\n3 el olijfolie\n2 eieren\n\n"
                  "Bereiding\nSnijd de tomaten en meng ze met de knoflook en de olie.")
        pg.wait_for_selector(".gang:nth-child(1).vol", timeout=20000)
        # Nagerecht: uit mijn eigen recepten
        pg.click(".gang:nth-child(3) button:has-text('Uit mijn recepten')")
        pg.click(".modal .zoek-item:has-text('Tiramisu')")
        pg.wait_for_selector(".gang:nth-child(3).vol", timeout=10000)
        # Hoofdgerecht weg, een eigen gang erbij
        pg.click(".gang:nth-child(2) .gang-kop .icon-btn")
        pg.click(".diner-nieuwe-gang")
        pg.keyboard.type("Kaasplank")
        self.assertEqual(pg.locator(".gang-naam").evaluate_all("els => els.map((e) => e.value)"), ["Voorgerecht", "Nagerecht", "Kaasplank"])
        # Voor 6 personen
        pg.click(".diner-personen button[aria-label='+']")
        pg.click(".diner-personen button[aria-label='+']")
        self.assertEqual(pg.locator(".diner-personen-n").inner_text(), "6")
        pg.fill(".diner-titel", "Zaterdag")
        # Boodschappenlijst: eieren uit twee gerechten samen, olijfolie bij "in huis"
        pg.click(".diner-tab:has-text('Boodschappenlijst')")
        eieren = pg.locator(".bl-item:has(.bl-naam:text-is('Eieren'))")
        # Tiramisu is al voor 6 (4 eieren); bij de bruschetta staat niet voor hoeveel personen (dus zoals in het recept: 2)
        self.assertEqual(eieren.locator(".bl-hoeveel").inner_text(), "6")
        self.assertIn("Voorgerecht", pg.locator(".bl-noot").inner_text())
        self.assertIn("Voorgerecht", eieren.locator(".bl-gangen").inner_text())
        self.assertIn("Nagerecht", eieren.locator(".bl-gangen").inner_text())
        self.assertEqual(pg.locator(".bl-item:has(.bl-naam:text-is('Knoflook')) .bl-hoeveel").inner_text(), "2 teentjes")
        self.assertEqual(pg.locator(".bl-inhuis .bl-naam").evaluate_all("els => els.map((e) => e.textContent)"), ["Olijfolie"])
        eieren.click()
        self.assertIn("af", eieren.get_attribute("class"))
        pg.fill(".bl-nieuw", "Bloemen")
        pg.keyboard.press("Enter")
        pg.wait_for_selector(".bl-rij .bl-naam:text-is('Bloemen')")
        # Bewaard (met account): na herladen alles terug, en in de zijbalk
        pg.wait_for_function("() => document.querySelector('.diner-status')?.textContent === 'Bewaard'", timeout=10000)
        pg.wait_for_url("**/diner/*")
        pg.reload()
        pg.wait_for_selector(".gang.vol")
        self.assertEqual(pg.locator(".diner-titel").input_value(), "Zaterdag")
        self.assertEqual(pg.locator(".gang-titel").all_inner_texts(), ["Bruschetta", "Tiramisu"])
        self.assertEqual(pg.locator(".sb-diner .sb-label").all_inner_texts(), ["Zaterdag"])
        pg.click(".diner-tab:has-text('Boodschappenlijst')")
        self.assertIn("af", pg.locator(".bl-item:has(.bl-naam:text-is('Eieren'))").get_attribute("class"))
        # Een gerecht openen (voor 6 personen) en terug
        pg.click(".diner-tab:has-text('Menu')")
        pg.locator(".gang-recept").first.click()
        pg.wait_for_selector("h1.recipe-title")
        self.assertIn("Terug naar Zaterdag", pg.locator(".diner-terug").inner_text())
        pg.click(".diner-terug")
        pg.wait_for_selector(".gang.vol")
        self.assertEqual(self.fouten, [])

    def test_recept_aan_diner_toevoegen(self):
        pg = self.pagina(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        self.account(pg)
        rid = self.recept(pg, "Pannenkoeken", ["250 g bloem", "500 ml melk", "2 eieren"])
        pg.goto(f"{self.url}/recipe/{rid}")
        pg.wait_for_selector("h1.recipe-title")
        pg.click("#top-actions .icon-btn[aria-label='Meer']")
        pg.click(".menu-item:has-text('Aan een diner toevoegen')")
        pg.click(".modal .pick-new")  # nieuw diner
        pg.click(".modal .pick:has-text('Nagerecht')")
        pg.wait_for_selector(".gang.vol")
        self.assertEqual(pg.locator(".gang.vol .gang-titel").inner_text(), "Pannenkoeken")
        pg.wait_for_url("**/diner/*", timeout=10000)
        self.assertEqual(self.fouten, [])

    def test_zoeken_in_je_recepten(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        self.recept(pg, "Spaghetti carbonara", ["400 g spaghetti", "150 g guanciale", "4 eidooiers"], prep_min=10, cook_min=15)
        self.recept(pg, "Griekse salade", ["4 tomaten", "1 komkommer", "200 g feta"], total_min=15)
        self.recept(pg, "Erwtensoep", ["500 g spliterwten", "1 rookworst"], total_min=150)
        pg.goto(self.url + "/zoeken")
        pg.wait_for_selector(".zoek-item")
        self.assertEqual(pg.locator(".zoek-item").count(), 3)
        pg.click(".chip:has-text('Italiaans')")
        self.assertEqual(pg.locator(".zoek-titel").all_inner_texts(), ["Spaghetti carbonara"])
        pg.click(".chip:has-text('Italiaans')")
        pg.click(".chip:has-text('tot 30 min')")
        self.assertEqual(sorted(pg.locator(".zoek-titel").all_inner_texts()), ["Griekse salade", "Spaghetti carbonara"])
        pg.fill(".zoek-input", "feta")
        self.assertEqual(pg.locator(".zoek-titel").all_inner_texts(), ["Griekse salade"])
        pg.click(".zoek-item")
        pg.wait_for_selector("h1.recipe-title:has-text('Griekse salade')")
        self.assertEqual(self.fouten, [])

    @unittest.skipUnless(test_bestanden.OCR, "rapidocr of een lettertype ontbreekt")
    def test_foto_van_een_kookboek(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        foto = os.path.join(self.map, "pagina.jpg")
        with open(foto, "wb") as f:
            f.write(test_bestanden.kookboekfoto())
        pg.goto(self.url + "/")
        pg.click(".composer-plus")
        with pg.expect_file_chooser() as kiezer:
            pg.click(".menu-item:has-text('Foto van een kookboek')")
        kiezer.value.set_files(foto)
        pg.wait_for_selector(".beoordeel-bar", timeout=120000)
        self.assertEqual(pg.locator(".beoordeel-foto img").count(), 1)
        # Naast de foto staat het recept in één kolom: de ingrediënten scrollen mee (niet over de bereiding heen)
        self.assertEqual(pg.eval_on_selector(".live-edit .ingredients", "e => getComputedStyle(e).position"), "static")
        # De foto is echt te zien naast het recept (niet tegengehouden door de CSP)
        pg.wait_for_function("() => { const i = document.querySelector('.beoordeel-foto img');"
                             " return i && i.complete && i.naturalWidth > 0; }", timeout=10000)
        items = pg.locator(".ing-groups .ed-row .ed-text").all_inner_texts()
        self.assertEqual(items, test_bestanden.Fotos.VERWACHT_INGR)
        self.assertEqual(pg.locator("h1.recipe-title").inner_text(), "Romige pompoensoep met geroosterde pitten")
        pg.click(".beoordeel-bar .btn-light")  # Klopt
        pg.wait_for_selector("article.recipe:not(.live-edit)")
        pg.click("#top-actions .btn-light")  # Bewaren
        pg.wait_for_selector("#top-actions .saved", timeout=10000)
        self.assertEqual(self.fouten, [])


    def kader(self, pg, x0, y0, x1, y1, W=1700, H=2300):
        """Een kader trekken op de foto (in pixels van de testfoto)."""
        vak = pg.locator(".aanwijs-laag").bounding_box()
        punt = lambda x, y: (vak["x"] + vak["width"] * x / W, vak["y"] + vak["height"] * y / H)  # noqa: E731
        pg.mouse.move(*punt(x0, y0))
        pg.mouse.down()
        pg.mouse.move(*punt((x0 + x1) / 2, (y0 + y1) / 2), steps=4)
        pg.mouse.move(*punt(x1, y1), steps=4)
        pg.mouse.up()

    def test_delen_aanwijzen(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        foto = os.path.join(self.map, "aanwijzen.jpg")
        with open(foto, "wb") as f:
            f.write(test_bestanden.kookboekfoto())
        pg.goto(self.url + "/")
        pg.click(".composer-plus")
        with pg.expect_file_chooser() as kiezer:
            pg.click(".menu-item:has-text('Foto van een kookboek')")
        kiezer.value.set_files(foto)
        pg.wait_for_selector(".beoordeel-bar", timeout=120000)
        # Zelf al iets veranderd dat niet opnieuw gelezen wordt: dat blijft
        pg.click(".live-edit .recipe-desc")
        pg.keyboard.type("Mijn favoriet")
        pg.click(".beoordeel-bar .beoordeel-aanwijs")
        pg.wait_for_selector(".aanwijs-img")
        pg.wait_for_function("() => document.querySelector('.aanwijs-img').naturalWidth > 0")
        self.assertTrue(pg.locator(".aanwijs-lees").is_disabled())
        # Geleid: titel, dan ingrediënten, dan bereiding
        self.assertEqual(pg.locator(".aanwijs-rol[aria-checked=true]").get_attribute("data-rol"), "titel")
        self.kader(pg, 100, 160, 1500, 360)
        self.assertEqual(pg.locator(".aanwijs-rol[aria-checked=true]").get_attribute("data-rol"), "ingredienten")
        self.kader(pg, 95, 600, 300, 1180)  # ruw: door de langere regels heen
        self.kader(pg, 820, 600, 1660, 2150)
        # Een tik is geen kader; een verkeerd kader weghalen
        vak = pg.locator(".aanwijs-laag").bounding_box()
        pg.mouse.click(vak["x"] + 20, vak["y"] + vak["height"] - 20)
        pg.click(".aanwijs-rol[data-rol=tip]")
        self.kader(pg, 100, 2000, 600, 2200)
        self.assertEqual(pg.locator(".aanwijs-kader").count(), 4)
        pg.locator(".aanwijs-kader.rol-tip .aanwijs-weg").click()
        # De porties: eerst als omschrijving getekend, dan verbeterd door de rol te kiezen
        pg.click(".aanwijs-rol[data-rol=omschrijving]")
        self.kader(pg, 100, 390, 1500, 450)
        pg.locator(".aanwijs-kader.rol-omschrijving").click()
        pg.click(".aanwijs-rol[data-rol=porties]")
        self.assertEqual(pg.locator(".aanwijs-kader").evaluate_all("els => els.map((e) => [...e.classList].find((c) => c.startsWith('rol-')))"),
                         ["rol-titel", "rol-ingredienten", "rol-bereiding", "rol-porties"])
        pg.click(".aanwijs-lees")
        pg.wait_for_selector(".aanwijs", state="detached")
        pg.wait_for_function("() => document.querySelector('.beoordeel-bar .ed-status')?.textContent.startsWith('Opnieuw gelezen')", timeout=120000)
        self.assertEqual(pg.locator("h1.recipe-title").inner_text(), "Romige pompoensoep met geroosterde pitten")
        self.assertEqual(pg.locator(".ing-groups .ed-row .ed-text").all_inner_texts(), test_bestanden.Fotos.VERWACHT_INGR)
        self.assertEqual(pg.locator(".step-groups .ed-row").count(), 4)
        self.assertEqual(pg.locator(".live-edit .ed-num").first.input_value(), "4")
        self.assertEqual(pg.locator(".live-edit .recipe-desc").inner_text(), "Mijn favoriet")
        # Nog een keer: de kaders staan er nog
        pg.click(".beoordeel-bar .beoordeel-aanwijs")
        pg.wait_for_selector(".aanwijs-kader")
        self.assertEqual(pg.locator(".aanwijs-kader").count(), 4)
        pg.keyboard.press("Escape")
        pg.wait_for_selector(".aanwijs", state="detached")
        pg.click(".beoordeel-bar .beoordeel-klopt")
        pg.wait_for_selector("article.recipe:not(.live-edit)")
        self.assertEqual(self.fouten, [])

    def test_diner_gang_uit_een_foto(self):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        self.account(pg)
        foto = os.path.join(self.map, "gang.jpg")
        with open(foto, "wb") as f:
            f.write(test_bestanden.kookboekfoto())
        pg.goto(self.url + "/diner")
        pg.wait_for_selector(".gang")
        pg.locator(".gang:nth-child(2) input[type=file]").set_input_files(foto)
        pg.wait_for_selector(".gang:nth-child(2).vol", timeout=120000)
        self.assertIn("Romige pompoensoep met geroosterde pitten", pg.locator(".gang:nth-child(2)").inner_text())
        self.assertEqual(self.fouten, [])


    def gebruiker(self, naam):
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        pg.goto(self.url + "/")
        email = f"{naam.lower()}{time.time_ns()}@voorbeeld.nl"
        self.api(pg, "POST", "register", {"email": email, "password": "geheim123", "name": naam})
        return pg, email

    def test_nieuwe_versie(self):
        """Staat er een nieuwe versie op de server, dan ververst de app zich als je niets onaf hebt; anders een knop."""
        versie = {"nu": "aaa"}
        pg = self.pagina(viewport={"width": 1280, "height": 900})
        pg.route("**/versie.json", lambda r: r.fulfill(status=200, content_type="application/json",
                                                       body=json.dumps({"versie": versie["nu"]})))
        pg.goto(self.url + "/")
        pg.wait_for_selector(".composer input[type=text]")
        pg.wait_for_timeout(400)  # de app onthoudt "aaa"
        pg.evaluate("() => { window.__oud = true; }")
        versie["nu"] = "bbb"
        pg.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        pg.wait_for_function("() => !window.__oud")  # niets onaf: vanzelf ververst
        pg.wait_for_selector(".composer input[type=text]")
        pg.wait_for_timeout(400)  # nu onthoudt hij "bbb"
        pg.fill(".composer input[type=text]", "https://www.voorbeeld.nl/recept")  # iets getypt: niet zomaar verversen
        versie["nu"] = "ccc"
        pg.evaluate("() => { window.__oud = true; document.dispatchEvent(new Event('visibilitychange')); }")
        pg.wait_for_selector(".nieuwe-versie")
        self.assertTrue(pg.evaluate("() => window.__oud === true"))
        self.assertIn("nieuwe versie", pg.inner_text(".nieuwe-versie"))
        pg.click(".nieuwe-versie button")
        pg.wait_for_function("() => !window.__oud")
        self.assertEqual(self.fouten, [])

    def test_dobbelsteen(self):
        """Gooi een soort gerecht: een recept van een ander komt zonder naam en zonder notities; bewerken maakt een kopie."""
        gast = self.pagina(viewport={"width": 1280, "height": 900})
        gast.goto(self.url + "/")
        gast.click(".composer-dobbel")
        gast.wait_for_selector(".modal .auth-form")  # eerst inloggen
        ben, _ = self.gebruiker("Ben")
        kruidcake = self.recept(ben, "Kruidcake", ["250 g bloem", "4 eieren"], ("Bak 60 minuten.",), notes="Geheim recept van Ben")
        anna, _ = self.gebruiker("Anna")
        anna.goto(self.url + "/")
        anna.click(".composer-dobbel")
        self.assertEqual(anna.locator(".menu .menu-item").all_inner_texts(), ["Voorgerecht", "Hoofdgerecht", "Nagerecht", "Snack", "Bakken"])
        anna.click(".menu .menu-item:has-text('Bakken')")
        anna.wait_for_selector(".dobbel-balk")
        anna.wait_for_url("**/dobbelsteen/bakken")
        self.assertEqual(anna.locator("h1.recipe-title").inner_text(), "Kruidcake")
        self.assertIn("van iemand anders", anna.locator(".dobbel-balk").inner_text())
        self.assertIn("Huisrecept", anna.locator(".recipe-head").inner_text())
        self.assertNotIn("Ben", anna.locator("#content").inner_text())  # geen naam, geen notities
        self.assertTrue(anna.locator("#top-actions button:has-text('Opslaan')").is_visible())
        # Nog een keer: er is maar één, dus weer deze
        anna.click(".dobbel-balk button:has-text('Nog een keer')")
        anna.wait_for_selector(".dobbel-balk")
        self.assertEqual(anna.locator("h1.recipe-title").inner_text(), "Kruidcake")
        # Bewerken bewaart een kopie bij Anna; het recept van Ben blijft zoals het was
        anna.click(".tool-edit")
        anna.wait_for_selector(".live-edit")
        self.assertIn("kopie", anna.locator(".ed-bar .ed-status").inner_text())
        anna.locator(".live-edit .ed-num").first.fill("8")
        anna.click(".ed-bar .btn-light")
        anna.wait_for_url("**/recipe/*")
        kopie = anna.url.rsplit("/", 1)[1]
        self.assertNotEqual(kopie, kruidcake)
        self.assertEqual(self.api(anna, "GET", f"recipes/{kopie}")["recipe"]["servings"], 8)
        self.assertEqual(self.api(ben, "GET", f"recipes/{kruidcake}")["recipe"]["servings"], 4)
        # Nu heeft Anna hem zelf: dezelfde taart telt één keer, en dan krijgt ze haar eigen kopie
        anna.goto(self.url + "/dobbelsteen/bakken")
        anna.wait_for_selector(".dobbel-balk")
        self.assertIn("uit je eigen receptenboek", anna.locator(".dobbel-balk").inner_text())
        self.assertIn("Eigen recept", anna.locator(".recipe-head").inner_text())
        # Ben zet in de instellingen uit dat zijn recepten meedoen
        ben.goto(self.url + "/")
        ben.click(".account-btn")
        ben.click(".menu-item:has-text('Instellingen')")
        with ben.expect_response(lambda r: r.url.endswith("/api/me") and r.request.method == "PATCH"):
            ben.click(".modal .set-row:has-text('Dobbelsteen') button:has-text('Uit')")
        self.assertFalse(self.api(ben, "GET", "me")["user"]["dobbelsteen"])
        self.assertEqual(self.fouten, [])

    def test_huishouden(self):
        anna, _ = self.gebruiker("Anna")
        lasagne = self.recept(anna, "Lasagne van Anna", ["250 g lasagnebladen", "500 g gehakt"])
        ben, ben_mail = self.gebruiker("Ben")
        self.recept(ben, "Stamppot van Ben", ["1 kg aardappelen"])
        # Anna nodigt Ben uit op zijn e-mailadres (via het accountmenu)
        anna.goto(self.url + "/")
        anna.click(".account-btn")
        anna.click(".menu-item:has-text('Huishouden')")
        anna.wait_for_url("**/huishouden")
        anna.wait_for_selector(".huis-form")
        anna.fill(".huis-form input[type=email]", ben_mail)
        anna.click(".huis-form button[type=submit]")
        anna.wait_for_selector(f".huis-lid:has-text('{ben_mail}')")
        # Ben ziet de uitnodiging in de zijbalk en doet mee
        ben.goto(self.url + "/")
        ben.wait_for_selector(".huis-kaart:has-text('Anna')")
        ben.click(".huis-kaart button:has-text('Meedoen')")
        ben.wait_for_selector(".sb-huis-kop")
        self.assertEqual(ben.locator(".huis-kaart").count(), 0)
        # Standaard dicht; uitklappen laat de recepten van Anna zien (zijn eigen recept staat erboven)
        self.assertEqual(ben.locator(".sb-huis-recept").count(), 0)
        ben.click(".sb-huis-kop")
        self.assertEqual(ben.locator(".sb-huis-recept").all_inner_texts(), ["Lasagne van Anna\nAnna"])
        self.assertIn("Stamppot van Ben", ben.locator(".sb-loose").inner_text())
        ben.click(".sb-huis-recept")
        ben.wait_for_selector("h1.recipe-title")
        self.assertIn("Recept van Anna", ben.locator(".huis-van").inner_text())
        self.assertTrue(ben.locator("#top-actions button:has-text('Bewaar een kopie')").is_visible())
        # Bewerken mag, en bewaart een kopie bij Ben; het recept van Anna blijft zoals het was
        ben.click(".tool-edit")
        ben.wait_for_selector(".live-edit")
        self.assertIn("kopie", ben.locator(".ed-bar .ed-status").inner_text())
        ben.locator(".live-edit .ed-num").first.fill("8")
        ben.click(".ed-bar .btn-light")
        ben.wait_for_function(f"() => /\\/recipe\\//.test(location.pathname) && !location.pathname.endsWith('/{lasagne}')")
        ben.wait_for_selector("article.recipe:not(.live-edit)")
        self.assertEqual(ben.locator(".huis-van").count(), 0)  # nu zijn eigen kopie
        kopie = ben.url.rsplit("/", 1)[1]
        self.assertEqual(self.api(ben, "GET", f"recipes/{kopie}")["recipe"]["servings"], 8)
        self.assertEqual(self.api(anna, "GET", f"recipes/{lasagne}")["recipe"]["servings"], 4)
        # Zoeken vindt ook de recepten van je huishouden
        ben.goto(self.url + "/zoeken")
        ben.fill(".zoek-input", "lasagne")
        self.assertEqual(sorted(ben.locator(".zoek-item .zoek-titel").all_inner_texts()), ["Lasagne van Anna", "Lasagne van Anna"])
        self.assertIn("van Anna", ben.locator(".zoek-item").last.inner_text() + ben.locator(".zoek-item").first.inner_text())
        # Een uitnodigingslink: Kees heeft nog geen account
        anna.goto(self.url + "/huishouden")
        anna.click("button:has-text('Maak een uitnodigingslink')")
        link = anna.locator(".huis-link-veld").input_value()
        self.assertIn("/huishouden/doe-mee/", link)
        kees = self.pagina(viewport={"width": 390, "height": 844})
        kees.goto(link)
        kees.wait_for_selector("h1:has-text('Uitnodiging voor')")
        kees.click(".huis-doe-mee button:has-text('Account maken')")
        kees.fill(".auth-form input[autocomplete=name]", "Kees")
        kees.fill(".auth-form input[type=email]", f"kees{time.time_ns()}@voorbeeld.nl")
        kees.fill(".auth-form input[type=password]", "geheim123")
        kees.click(".auth-form button[type=submit]")
        kees.click(".huis-doe-mee button:has-text('Meedoen')")
        kees.wait_for_url("**/huishouden")
        kees.wait_for_selector(".huis-lid:has-text('Kees')")
        self.assertEqual(kees.locator(".huis-lid .huis-lid-noem").all_inner_texts(), ["Anna", "Ben", "Kees"])
        self.assertEqual(self.fouten, [])


if __name__ == "__main__":
    unittest.main()
