import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from recipai.extract import extract_recipe, extract_from_text, parse_duration, page_text
from recipai.fetch import normalise_url, FetchError, _is_public
from recipai.translate import split_prefix, detect_lang

F = os.path.join(os.path.dirname(__file__), "fixtures")
def load(n):
    with open(os.path.join(F, n), encoding="utf-8") as f: return f.read()

class T(unittest.TestCase):
    def test_jsonld(self):
        r, _, _ = extract_recipe(load("jsonld_graph.html"), "https://www.example.com/cookies")
        self.assertEqual(r["title"], "Best Chocolate Chip Cookies & More")
        self.assertEqual(r["description"], "Soft & chewy.")
        self.assertEqual(r["image"], "https://example.com/c1.jpg")
        self.assertEqual(r["servings"], 24); self.assertEqual(r["yield_text"], "24 cookies")
        self.assertEqual((r["prep_min"], r["cook_min"], r["total_min"]), (15, 12, 87))
        self.assertEqual([g["name"] for g in r["ingredient_groups"]], ["", "For the topping"])
        self.assertEqual([g["name"] for g in r["instruction_groups"]], ["Dough", "Bake"])
        self.assertEqual(r["instruction_groups"][0]["steps"][1], "Whisk flour & soda.")
        self.assertEqual(r["source_name"], "Test Kitchen"); self.assertEqual(r["method"], "jsonld")
        self.assertEqual(r["keywords"], ["cookies", "dessert", "chocolate"])
    def test_microdata(self):
        r, _, _ = extract_recipe(load("microdata.html"), "https://www.oma.nl/taart")
        self.assertEqual(r["method"], "microdata"); self.assertEqual(r["title"], "Oma's appeltaart")
        self.assertEqual(r["ingredient_groups"][0]["items"], ["300 g zelfrijzend bakmeel", "200 g roomboter", "1 kg appels"])
        self.assertEqual(len(r["instruction_groups"][0]["steps"]), 3)
        self.assertEqual(r["image"], "https://www.oma.nl/img/taart.jpg"); self.assertEqual(r["servings"], 8)
        self.assertEqual(r["author"], "Oma Jo"); self.assertEqual(r["source_name"], "oma.nl")
    def test_heuristic(self):
        r, _, _ = extract_recipe(load("plain.html"), "https://blog.nl/pesto")
        self.assertEqual(r["method"], "heuristic"); self.assertEqual(r["title"], "Snelle pasta pesto")
        self.assertEqual(len(r["ingredient_groups"][0]["items"]), 4)
        self.assertEqual(len(r["instruction_groups"][0]["steps"]), 3)
    def test_text(self):
        r = extract_from_text("Pannenkoeken\nLekker voor zondag\nIngrediënten\n- 250 g bloem\n- 2 eieren\n- 500 ml melk\nBereiding\n1. Meng alles tot een glad beslag.\n2. Bak dunne pannenkoeken.")
        self.assertEqual(r["title"], "Pannenkoeken"); self.assertEqual(r["ingredient_groups"][0]["items"][0], "250 g bloem")
        self.assertEqual(r["instruction_groups"][0]["steps"][1], "Bak dunne pannenkoeken.")
    def test_duration(self):
        self.assertEqual(parse_duration("PT1H30M"), 90); self.assertEqual(parse_duration("P0DT0H20M"), 20)
        self.assertEqual(parse_duration("1 uur 15 min"), 75); self.assertEqual(parse_duration("PT0.5H"), 30)
    def test_url(self):
        self.assertEqual(normalise_url("kijk dit https://x.nl/a?b=1 lekker!"), "https://x.nl/a?b=1")
        self.assertEqual(normalise_url("www.ah.nl/allerhande"), "https://www.ah.nl/allerhande")
        for bad in ["ftp://x", "javascript:alert(1)", "http://user:pw@x.nl", ""]:
            with self.assertRaises(FetchError): normalise_url(bad)
        for ip in ["127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "100.64.0.1", "0.0.0.0", "fc00::1"]:
            self.assertFalse(_is_public(ip), ip)
        self.assertTrue(_is_public("93.184.216.34"))
    def test_pagetext(self):
        _, root, _ = extract_recipe(load("plain.html"), "https://blog.nl/pesto")
        t = page_text(root); self.assertIn("250 g pasta", t); self.assertNotIn("Contact", t)

    def test_translate_helpers(self):
        self.assertEqual(split_prefix("2 1/4 cups (281g) all-purpose flour"), ("2 1/4 cups", "(281g) all-purpose flour"))
        self.assertEqual(split_prefix("2-3 el olijfolie"), ("2-3 el", "olijfolie"))
        self.assertEqual(split_prefix("pinch of salt"), ("", "pinch of salt"))
        de = {"title": "Pfannkuchen", "ingredient_groups": [{"items": ["250 g Mehl", "2 Eier"]}],
              "instruction_groups": [{"steps": ["Das Mehl mit den Eiern und der Milch in einer Schüssel verrühren.", "Die Pfanne erhitzen und den Teig für etwa 2 Minuten backen, bis alles goldbraun ist."]}]}
        self.assertEqual(detect_lang(de), "de")
        nl = {"title": "Pannenkoeken", "ingredient_groups": [{"items": ["250 g bloem", "2 eieren"]}],
              "instruction_groups": [{"steps": ["Meng de bloem met de eieren en de melk in een kom tot een glad beslag.", "Verhit de pan en bak de pannenkoeken in ongeveer 2 minuten goudbruin."]}]}
        self.assertEqual(detect_lang(nl, "en"), "nl")

if __name__ == "__main__": unittest.main()
