"""De eigen vertaler met echte modellen. Draait alleen als ctranslate2 er is en RECIPAI_MODELLEN naar
een map met modellen wijst (in CI: opgehaald uit de release van RecipAI zelf)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("RECIPAI_VERTALER_KWALITEIT", "hoog")

from recipai import translate as T  # noqa: E402
from recipai import vertaler as V  # noqa: E402

KLAAR = bool(os.environ.get("RECIPAI_MODELLEN")) and V.Vertaler.runtime_ok()
if os.environ.get("RECIPAI_VERTALER_VERPLICHT") == "1" and not KLAAR:
    raise RuntimeError("De vertaler moet hier getest worden, maar ctranslate2 of de modellen ontbreken.")


@unittest.skipUnless(KLAAR, "geen modellen of geen ctranslate2")
class Echt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = V.Vertaler()

    def nl(self, soort, tekst, bron):
        uit = self.v.vertaal([(soort, tekst)], bron, "nl")[0]
        self.assertNotIn("⁇", uit)
        return uit

    def test_engels(self):
        uit = self.nl("stap", "Preheat the oven to 350°F. Whisk the eggs with the sugar until fluffy.", "en")
        self.assertIn("350°F", uit)
        self.assertRegex(uit.lower(), r"oven")
        self.assertRegex(uit.lower(), r"klop|mix")
        self.assertIn("eieren", uit.lower())

    def test_ingredient(self):
        self.assertEqual(self.nl("ingr", "all-purpose flour", "en"), "bloem")
        self.assertIn("boter", self.nl("ingr", "unsalted butter, softened", "en").lower())

    def test_duits(self):
        self.assertRegex(self.nl("stap", "Die Zwiebeln in feine Würfel schneiden.", "de").lower(), r"\bui(en)?\b")

    def test_frans_recept(self):
        r = {"title": "Gâteau au chocolat", "lang": "fr",
             "ingredient_groups": [{"name": "", "items": ["200 g de beurre", "3 œufs", "1 c. à soupe de sucre"]}],
             "instruction_groups": [{"name": "", "steps": ["Faites fondre le chocolat avec le beurre."]}]}
        uit = T.translate_recipe(r, "nl")
        items = uit["ingredient_groups"][0]["items"]
        self.assertTrue(items[0].startswith("200 g "), items)
        self.assertIn("boter", items[0].lower())
        self.assertTrue(items[2].startswith("1 c. à soupe "), items)
        self.assertIn("chocolade", uit["instruction_groups"][0]["steps"][0].lower())
        self.assertEqual((uit["lang"], uit["translated_from"]), ("nl", "fr"))


if __name__ == "__main__":
    unittest.main()
