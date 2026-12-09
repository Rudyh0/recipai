"""Tests voor de eigen vertaler zonder echte modellen: de regels, de bescherming en de route door de modellen."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RECIPAI_MODELLEN_DOWNLOAD"] = "0"
os.environ["RECIPAI_VERTALER_KWALITEIT"] = "hoog"

from recipai import keukentaal as K  # noqa: E402
from recipai import translate as T  # noqa: E402
from recipai import vertaler as V  # noqa: E402


class Nep:
    """Doet alsof het een vertaalmodel is: elke zin gaat door een functie per modelnaam."""

    def __init__(self, naam, regels, log):
        self.naam, self.regels, self.log = naam, regels, log

    def vertaal(self, zinnen, token=""):
        self.log.append(self.naam)
        f = self.regels.get(self.naam, lambda z: z)
        return [f(z) for z in zinnen]


def nep_vertaler(regels):
    v = V.Vertaler()
    log = []
    v.model = lambda naam: Nep(naam, regels, log)
    v.bestaat = lambda naam: True
    return v, log


class Bescherming(unittest.TestCase):
    def test_maten_en_breuken_blijven_heel(self):
        tekst, codes = K.voorbewerk("Bake at 350°F with 1/2 cup sugar and 8 oz cheese.", "en", "nl")
        vervangen = [v for _, v in codes]
        self.assertIn("350°F", vervangen)
        self.assertIn("1/2", vervangen)
        self.assertIn("8 oz", vervangen)
        self.assertNotIn("350", tekst)
        # Het "model" verandert de woorden maar laat de codes staan
        uit = K.nabewerk(tekst.replace("Bake at", "Bak op").replace("with", "met"), codes,
                         "Bake at 350°F with 1/2 cup sugar and 8 oz cheese.", "en", "nl")
        self.assertIn("350°F", uit)
        self.assertIn("8 oz", uit)

    def test_vaste_termen(self):
        tekst, codes = K.voorbewerk("Mix the all-purpose flour with baking soda.", "en", "nl")
        self.assertIn(("ZZA", "bloem"), codes)
        self.assertIn("zuiveringszout", [v for _, v in codes])

    def test_verloren_code(self):
        tekst, codes = K.voorbewerk("Add 2 oz butter.", "en", "nl")
        with self.assertRaises(K.CodeKwijt):
            K.nabewerk("Voeg boter toe.", codes, "Add 2 oz butter.", "en", "nl")

    def test_ongepast_of_ontspoord(self):
        with self.assertRaises(K.Mislukt):
            K.nabewerk("Strooi de nigger erover.", [], "Posypać czarnuszką.", "pl", "nl")
        with self.assertRaises(K.Mislukt):
            K.nabewerk("roer roer roer roer roer roer roer", [], "Stir.", "en", "nl")

    def test_bronwoordenlijst(self):
        tekst, codes = K.voorbewerk("Składnik: 1 łyżeczka czarnuszki", "pl", "en")
        self.assertIn("nigella seeds", [v for _, v in codes])
        # Een los voorzetsel uit een woordgroep mag nooit apart vervangen worden
        tekst, codes = K.voorbewerk("Odciąć liście z kalafiora", "pl", "en")
        self.assertEqual(codes, [])


class Nederlands(unittest.TestCase):
    def nl(self, s):
        return K.nabewerk(s, [], s, "en", "nl")

    def test_correcties(self):
        self.assertEqual(self.nl("Voeg peterselie."), "Voeg peterselie toe.")
        self.assertEqual(self.nl("Voeg de uien toe."), "Voeg de uien toe.")
        self.assertEqual(self.nl("Voeg de bloem bij het mengsel."), "Voeg de bloem bij het mengsel.")
        self.assertIn("200 °C", self.nl("Verwarm de oven tot 200 degrees C."))

    def test_gemelde_letterlijke_vertalingen(self):
        # Uit de melding: "huidloze kip", "Licht geslagen ei", "Neem het rundvleesmengsel en vorm in cilindrische vormen"
        self.assertEqual(self.nl("2 huidloze kipfilets"), "2 kipfilets zonder vel")
        self.assertEqual(self.nl("botloze huidloze kippendijen"), "kippendijen zonder bot en vel")
        self.assertEqual(self.nl("Licht geslagen ei"), "Losgeklopt ei")
        self.assertEqual(self.nl("1 groot ei, licht geslagen"), "1 groot ei, losgeklopt")
        self.assertEqual(self.nl("Neem het rundvleesmengsel en vorm in cilindrische vormen."),
                         "Vorm het gehaktmengsel tot langwerpige rolletjes.")
        self.assertEqual(self.nl("Vorm het deeg in een bal, bedek en laat rusten."), "Vorm het deeg tot een bal, dek af en laat rusten.")
        self.assertEqual(self.nl("Ontglazuur de pan met het citroensap."), "Blus de pan af met het citroensap.")
        self.assertEqual(self.nl("Deeg de kip droog met papieren handdoeken."), "Dep de kip droog met keukenpapier.")
        self.assertEqual(self.nl("Giet de saus erover, keer terug naar de oven en bak tot bubbelig."),
                         "Giet de saus erover, zet terug in de oven en bak tot het borrelt.")
        self.assertEqual(self.nl("Klop in de room en sudderen tot de saus dikker wordt."),
                         "Klop de room erdoor en laat sudderen tot de saus dikker wordt.")
        self.assertEqual(self.nl("Verwarm de oven voor op 400°F en smeert een ovenschaal licht."),
                         "Verwarm de oven voor op 400°F en vet een ovenschaal licht in.")
        self.assertEqual(self.nl("Gemakkelijk doordeweekse citroen kip"), "Makkelijke doordeweekse citroenkip")
        self.assertEqual(self.nl("Schep de aarde om."), "Schep de aarde om.")  # niets aan de hand: niets veranderen

    def test_beste_zin_kiezen(self):
        self.assertEqual(K.kies("Whisk the eggs.", ["Whisk de eieren.", "Klop de eieren."]), "Klop de eieren.")
        self.assertGreater(K.engels_over("Roer de saucepan until smooth"), 0)
        self.assertEqual(K.engels_over("Roer tot het glad is"), 0)

    def test_verpakking_en_woordenlijst(self):
        self.assertEqual(K.verpakking("can black beans", "en"), "can of black beans")
        self.assertEqual(K.verpakking("can of tomatoes", "en"), "can of tomatoes")
        self.assertEqual(K.vaste_vertaling("all-purpose flour", "en", "nl"), "bloem")


class Route(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(V.plan("nl", "nl", "stap"), [])
        self.assertEqual(V.plan("en", "nl", "ingr"), [("en-nl", "")])
        self.assertEqual(V.plan("fr", "nl", "stap"), [("fr-en", ""), ("gmw-gmw-big", ">>nld<<")])
        self.assertEqual(V.plan("hu", "nl", "ingr"), [("hu-en-big", ""), ("en-nl", "")])
        self.assertEqual(V.plan("xx", "en", "stap"), [("mul-en", "")])
        self.assertIsNone(V.plan("fr", "de", "stap"))

    def test_geen_kapotte_modellen(self):
        for kapot in ("it-en-big", "el-en-big", "ces_slk-en-big"):
            self.assertNotIn(kapot, V.NAAR_EN.values())

    def test_zinnen(self):
        self.assertEqual(V.zinnen("Bak ca. 5 min. op laag vuur. Roer dan."), ["Bak ca. 5 min. op laag vuur.", "Roer dan."])
        self.assertEqual(V.zinnen("Stir."), ["Stir."])

    def test_drager_en_tekens(self):
        self.assertEqual(V._DRAGER_WEG.sub("", "Ingrediënt: 2 eieren"), "2 eieren")
        self.assertEqual(V._DRAGER_WEG.sub("", "Onderdeel: zout"), "zout")
        self.assertEqual(V._herstel_onbekend("saut ⁇ the cr ⁇ me"), "sauté the crème")
        self.assertEqual(V._MEERVOUD.sub(r"\1\2", "2 Zwiebel(n)"), "2 Zwiebeln")


class Pijplijn(unittest.TestCase):
    def test_via_engels_met_tweede_mening(self):
        v, log = nep_vertaler({
            "pl-en": lambda z: z.replace("Mieszać", "Stir"),
            "gmw-gmw-big": lambda z: z.replace("Stir", "Whisk"),  # het grote model laat Engels staan
            "en-nl": lambda z: z.replace("Stir", "Roer"),
        })
        self.assertEqual(v.vertaal([("stap", "Mieszać.")], "pl", "nl"), ["Roer."])
        self.assertEqual(log, ["pl-en", "gmw-gmw-big", "en-nl"])

    def test_ongepast_houdt_origineel(self):
        v, _ = nep_vertaler({"pl-en": lambda z: "Sprinkle with niggers.", "mul-en": lambda z: "Sprinkle with niggers."})
        self.assertEqual(v.vertaal([("stap", "Posypać xyz.")], "pl", "nl"), ["Posypać xyz."])

    def test_ongepast_tweede_kans_met_algemeen_model(self):
        v, log = nep_vertaler({"pl-en": lambda z: "Sprinkle with niggers.", "mul-en": lambda z: "Sprinkle."})
        uit = v.vertaal([("stap", "Posypać xyz.")], "pl", "nl")
        self.assertIn("mul-en", log)
        self.assertNotIn("nigger", uit[0].lower())

    def test_ingredient_met_drager(self):
        v, _ = nep_vertaler({"en-nl": lambda z: z.replace("Ingredient:", "Ingrediënt:").replace("butter", "boter")})
        self.assertEqual(v.vertaal([("ingr", "butter")], "en", "nl"), ["boter"])

    def test_cache(self):
        v, log = nep_vertaler({})
        v.vertaal([("stap", "Stir well.")], "en", "nl")
        n = len(log)
        v.vertaal([("stap", "Stir well.")], "en", "nl")
        self.assertEqual(len(log), n)

    def test_zonder_modellen_niet_beschikbaar(self):
        os.environ["RECIPAI_MODELLEN"] = "/bestaat/niet"
        try:
            self.assertFalse(V.Vertaler().beschikbaar())
        finally:
            del os.environ["RECIPAI_MODELLEN"]


class Recept(unittest.TestCase):
    def test_hoeveelheid_blijft_staan(self):
        self.assertEqual([x.strip() for x in T.split_prefix("2 łyżki oliwy")], ["2 łyżki", "oliwy"])
        self.assertEqual(T.split_prefix("1 c. à soupe d'huile")[1].strip(), "d'huile")
        self.assertEqual([x.strip() for x in T.split_prefix("200 g suiker")], ["200 g", "suiker"])

    def test_taal_herkennen(self):
        r = {"title": "Gâteau au chocolat", "ingredient_groups": [{"items": ["200 g de chocolat", "3 œufs"]}],
             "instruction_groups": [{"steps": ["Faites fondre le chocolat avec le beurre et mélangez les œufs."]}]}
        self.assertEqual(T.detect_lang(r, ""), "fr")


if __name__ == "__main__":
    unittest.main()
