"""Recepten uit bestanden: Word (.docx), OpenDocument (.odt), RTF, tekst, PDF, opgeslagen webpagina's en foto's
van een kookboek (OCR). De OCR-tests draaien alleen als rapidocr en een lettertype met breuktekens er zijn
(verplicht met RECIPAI_OCR_VERPLICHT=1)."""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("RECIPAI_LOG", "0")
from recipai import bestanden, ocr, structuur, web  # noqa: E402

LETTERS = [p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                       "/usr/share/fonts/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/TTF/DejaVuSerif.ttf") if os.path.exists(p)]
OCR = ocr.beschikbaar() and bool(LETTERS)
if os.environ.get("RECIPAI_OCR_VERPLICHT") == "1" and not OCR:
    raise RuntimeError("Het lezen van foto's moet hier getest worden, maar rapidocr of een lettertype ontbreekt.")

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(alineas, tabel=None):
    """alineas: [(tekst, stijl, lijst)] met lijst None | 'bullet' | 'decimal'"""
    body = []
    for tekst, stijl, lijst in alineas:
        ppr = ""
        if stijl or lijst:
            ppr = "<w:pPr>" + (f'<w:pStyle w:val="{stijl}"/>' if stijl else "") + (
                f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{1 if lijst == "bullet" else 2}"/></w:numPr>' if lijst else "") + "</w:pPr>"
        body.append(f'<w:p>{ppr}<w:r><w:t xml:space="preserve">{tekst}</w:t></w:r></w:p>')
    if tabel:
        rijen = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in rij) + "</w:tr>" for rij in tabel)
        body.insert(3, f"<w:tbl>{rijen}</w:tbl>")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>{"".join(body)}</w:body></w:document>')
        z.writestr("word/numbering.xml", f'''<?xml version="1.0" encoding="UTF-8"?><w:numbering {W}>
<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>
<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num></w:numbering>''')
        z.writestr("word/styles.xml", f'''<?xml version="1.0" encoding="UTF-8"?><w:styles {W}>
<w:style w:type="paragraph" w:styleId="Titel"><w:name w:val="Title"/></w:style>
<w:style w:type="paragraph" w:styleId="Kop2"><w:name w:val="heading 2"/></w:style></w:styles>''')
    return b.getvalue()


def odt(inhoud):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"><office:automatic-styles>
<text:list-style style:name="L2"><text:list-level-style-number text:level="1"/></text:list-style></office:automatic-styles>
<office:body><office:text>{inhoud}</office:text></office:body></office:document-content>''')
    return b.getvalue()


def pdf(regels):
    """Een PDF met echte tekst. regels: [(tekst, x, y, grootte)] in punten, y van boven."""
    inhoud = []
    for tekst, x, y, g in regels:
        t = tekst.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        inhoud.append(f"BT /F1 {g} Tf {x} {842 - y} Td ({t}) Tj ET")
    stroom = "\n".join(inhoud).encode("cp1252")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length " + str(len(stroom)).encode() + b" >>\nstream\n" + stroom + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    uit = b"%PDF-1.4\n"
    plekken = []
    for i, o in enumerate(objs, 1):
        plekken.append(len(uit))
        uit += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(uit)
    uit += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010d} 00000 n \n".encode() for p in plekken)
    return uit + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def kookboekfoto(draai=0, kolommen=True):
    """Een kookboekpagina zoals een foto: titel over twee regels, porties, ingrediënten met breuktekens en een
    afgebroken regel, en genummerde stappen (in twee kolommen, of onder elkaar)."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    f = lambda n: ImageFont.truetype(LETTERS[0], n)  # noqa: E731
    img = Image.new("RGB", (1700, 2300), (247, 243, 234))
    d = ImageDraw.Draw(img)
    d.text((110, 70), "Uit oma's keuken", fill=(110, 110, 110), font=f(30))
    d.text((110, 170), "Romige pompoensoep met", fill=(20, 20, 20), font=f(78))
    d.text((110, 270), "geroosterde pitten", fill=(20, 20, 20), font=f(78))
    d.text((110, 400), "Voor 4 personen · Bereidingstijd: 45 minuten", fill=(60, 60, 60), font=f(34))
    ingr = ["1 kg pompoen", "2 uien", "½ tl kaneel", "¼ l slagroom", "1½ el olijfolie", "750 ml groentebouillon",
            "2 teentjes knoflook (fijn-", "  gehakt)", "zout en peper"]
    stappen = ["1. Verwarm de oven voor op 200 °C. Snijd de pompoen in blokjes.",
               "2. Fruit de uien en de knoflook in de olijfolie tot ze zacht zijn.",
               "3. Voeg de pompoen, de kaneel en de bouillon toe en laat 25 minuten koken.",
               "4. Pureer de soep, roer de slagroom erdoor en breng op smaak."]
    y = 520
    d.text((110, y), "Ingrediënten", fill=(150, 60, 20), font=f(48))
    y += 90
    for x in ingr:
        d.text((150 if x.startswith("  ") else 110, y), x.strip(), fill=(25, 25, 25), font=f(38))
        y += 62
    if kolommen:
        x0, y = 830, 520
        breedte = 22
    else:
        x0, y = 110, y + 60
        breedte = 48
    d.text((x0, y), "Bereiding", fill=(150, 60, 20), font=f(48))
    y += 90
    import textwrap
    for s in stappen:
        for i, regel in enumerate(textwrap.wrap(s, breedte)):
            d.text((x0 if i == 0 else x0 + 44, y), regel, fill=(25, 25, 25), font=f(38))
            y += 56
        y += 34
    d.text((820, 2190), "87", fill=(110, 110, 110), font=f(30))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    if draai:
        img = img.rotate(draai, expand=True, fillcolor=(40, 40, 40))
    b = io.BytesIO()
    img.save(b, "JPEG", quality=88)
    return b.getvalue()


class Bestanden(unittest.TestCase):
    def test_word(self):
        d = docx([("Stoofvlees met friet", "Titel", None), ("Voor 4 personen · Bereidingstijd: 3 uur", None, None),
                  ("Ingrediënten", "Kop2", None), ("1 kg runderlappen", None, "bullet"), ("2 uien", None, "bullet"),
                  ("2 el stroop", None, "bullet"), ("zout en peper", None, "bullet"),
                  ("Bereiding", "Kop2", None), ("Snijd het vlees in blokken en bak het bruin in de boter.", None, "decimal"),
                  ("Voeg de uien, stroop en het bier toe en laat 3 uur zachtjes stoven.", None, "decimal")],
                 tabel=[["1", "fles bruin bier (33 cl)"]])
        r, onzeker, info = bestanden.lees([("stoofvlees.docx", d)])
        self.assertEqual(r["title"], "Stoofvlees met friet")
        self.assertEqual((r["servings"], r["total_min"]), (4, 180))
        self.assertEqual(r["ingredient_groups"][0]["items"], ["1 fles bruin bier (33 cl)", "1 kg runderlappen", "2 uien", "2 el stroop", "zout en peper"])
        self.assertEqual(len(r["instruction_groups"][0]["steps"]), 2)
        self.assertEqual((onzeker, info["soort"]), ([], "docx"))

    def test_opendocument(self):
        inhoud = ('<text:h text:outline-level="1">Pannenkoeken</text:h><text:p>Voor 4 personen</text:p>'
                  '<text:h text:outline-level="2">Ingrediënten</text:h><text:list text:style-name="L1"><text:list-item><text:p>250 g bloem</text:p>'
                  '</text:list-item><text:list-item><text:p>500 ml melk</text:p></text:list-item><text:list-item><text:p>2 eieren</text:p></text:list-item></text:list>'
                  '<text:h text:outline-level="2">Bereiding</text:h><text:list text:style-name="L2"><text:list-item><text:p>Meng alles tot een glad beslag.'
                  '</text:p></text:list-item><text:list-item><text:p>Bak de pannenkoeken goudbruin.</text:p></text:list-item></text:list>')
        r, _, info = bestanden.lees([("pannenkoeken.odt", odt(inhoud))])
        self.assertEqual((r["title"], r["servings"], info["soort"]), ("Pannenkoeken", 4, "odt"))
        self.assertEqual(r["ingredient_groups"][0]["items"], ["250 g bloem", "500 ml melk", "2 eieren"])
        self.assertEqual(r["instruction_groups"][0]["steps"], ["Meng alles tot een glad beslag.", "Bak de pannenkoeken goudbruin."])

    def test_rtf_en_tekst(self):
        rtf = (r"{\rtf1\ansi\ansicpg1252{\fonttbl{\f0 Arial;}}\f0 Appeltaart\par\par Ingredi\'ebnten\par 200 g boter\par 200 g suiker\par"
               r" 1 kg appels\par\par Bereiding\par Meng de boter met de suiker en kneed er een deeg van.\par}")
        r, _, info = bestanden.lees([("appeltaart.rtf", rtf.encode("cp1252"))])
        self.assertEqual((r["title"], info["soort"]), ("Appeltaart", "rtf"))
        self.assertEqual(r["ingredient_groups"][0]["items"], ["200 g boter", "200 g suiker", "1 kg appels"])
        tekst = "# Tomatensoep\n\nVoor 2 personen\n\n## Ingrediënten\n- 1 kg tomaten\n- 1 ui\n\n## Bereiding\n1. Snijd de tomaten.\n2. Kook ze 20 minuten met de ui.\n"
        r, _, _ = bestanden.lees([("soep.md", tekst.encode())])
        self.assertEqual((r["title"], r["servings"]), ("Tomatensoep", 2))
        self.assertEqual(r["instruction_groups"][0]["steps"], ["Snijd de tomaten.", "Kook ze 20 minuten met de ui."])

    def test_pdf_met_kolommen(self):
        if not shutil.which("pdftotext"):
            self.skipTest("pdftotext ontbreekt")
        p = pdf([("Pasta met pesto", 60, 80, 26), ("Voor 2 personen", 60, 115, 11),
                 ("Ingredienten", 60, 150, 14), ("200 g spaghetti", 60, 170, 11), ("1 potje pesto", 60, 185, 11), ("50 g pijnboompitten", 60, 200, 11),
                 ("Bereiding", 260, 150, 14), ("Kook de spaghetti volgens de", 260, 170, 11), ("verpakking. Rooster de pijnboompitten", 260, 185, 11),
                 ("in een droge pan.", 260, 200, 11), ("Meng de pasta met de pesto en strooi de", 260, 222, 11), ("pijnboompitten erover.", 260, 237, 11),
                 ("12", 290, 810, 9)])
        r, _, info = bestanden.lees([("pasta.pdf", p)])
        self.assertEqual((r["title"], r["servings"], info["soort"]), ("Pasta met pesto", 2, "pdf"))
        self.assertEqual(r["ingredient_groups"][0]["items"], ["200 g spaghetti", "1 potje pesto", "50 g pijnboompitten"])
        self.assertEqual(r["instruction_groups"][0]["steps"], ["Kook de spaghetti volgens de verpakking. Rooster de pijnboompitten in een droge pan.",
                                                               "Meng de pasta met de pesto en strooi de pijnboompitten erover."])

    def test_webpagina(self):
        html = open(os.path.join(os.path.dirname(__file__), "fixtures", "cookies.html"), "rb").read()
        r, _, info = bestanden.lees([("cookies.html", html)])
        self.assertIn("Cookies", r["title"])
        self.assertEqual(info["soort"], "html")

    def test_wat_niet_kan(self):
        def fout(naam, data):
            with self.assertRaises(bestanden.BestandFout) as c:
                bestanden.lees([(naam, data)])
            return c.exception.code
        self.assertEqual(fout("x.bin", bytes(range(256)) * 20), "bestand_soort")
        self.assertEqual(fout("foto.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 100), "heic")
        kwaad = docx([("x", None, None)])
        b = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(kwaad)) as z, zipfile.ZipFile(b, "w") as z2:
            for n in z.namelist():
                inhoud = z.read(n)
                if n == "word/document.xml":
                    inhoud = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><w:document ' + W.encode() + b'><w:body><w:p><w:r><w:t>&a;</w:t></w:r></w:p></w:body></w:document>'
                z2.writestr(n, inhoud)
        self.assertEqual(fout("kwaad.docx", b.getvalue()), "bestand_onleesbaar")
        self.assertEqual(fout("leeg.txt", "Alleen een zin zonder recept.".encode()), "geen_recept")
        with self.assertRaises(bestanden.BestandFout) as c:
            bestanden.lees([("x.txt", b"a")] * 13)
        self.assertEqual(c.exception.code, "te_veel_bestanden")


class Structuur(unittest.TestCase):
    """Van regels met een plek op de pagina naar een recept (zonder OCR)."""

    def regel(self, tekst, x, y, h=40, w=None):
        return {"tekst": tekst, "x0": x, "y0": y, "x1": x + (w or len(tekst) * h * 0.5), "y1": y + h, "h": h, "score": 1.0, "zwak": []}

    def test_titel_kolommen_afgebroken_regels(self):
        R = self.regel
        p = {"breedte": 1600, "hoogte": 2200, "regels": [
            R("Kookboek", 100, 40, 28), R("Granenbowl met geroosterde", 100, 150, 90), R("kip en groenten", 100, 250, 70),
            R("4 personen", 100, 360), R("Ingrediënten", 100, 440), R("Bereiding", 820, 440),
            R("1 venkelknol (in 6", 100, 500), R("parten)", 130, 548), R("olijfolie", 100, 600), R("½ tl za'atar", 100, 650),
            R("250 g granen naar keuze", 100, 700, w=610), R("(bijv. couscous of een", 130, 748), R("mix)", 130, 796),
            R("40 g gepelde", 100, 850), R("pistachenootjes", 130, 898),
            R("1. Verwarm de oven op 180 °C. Snijd de", 820, 500, w=700), R("venkel in parten.", 820, 548),
            R("2. Rooster de venkel 10 minuten en voeg", 820, 610, w=700), R("dan de kip toe.", 820, 658),
            R("87", 780, 2120, 26)]}
        r, onzeker = structuur.maak_recept(structuur.regels_uit_paginas([p]))
        self.assertEqual(r["title"], "Granenbowl met geroosterde kip en groenten")
        self.assertEqual(r["servings"], 4)
        self.assertEqual(r["ingredient_groups"][0]["items"], ["1 venkelknol (in 6 parten)", "olijfolie", "½ tl za'atar",
                                                              "250 g granen naar keuze (bijv. couscous of een mix)", "40 g gepelde pistachenootjes"])
        self.assertEqual(r["instruction_groups"][0]["steps"], ["Verwarm de oven op 180 °C. Snijd de venkel in parten.",
                                                               "Rooster de venkel 10 minuten en voeg dan de kip toe."])
        self.assertEqual(onzeker, [])

    def test_twijfel_wordt_doorgegeven(self):
        R = self.regel
        regels = [R("Soep", 100, 100, 80), R("Ingrediënten", 100, 300), R("1 ui", 100, 360), {**R("½ l melk", 100, 410), "zwak": [(0, 1)], "score": 0.7},
                  R("Bereiding", 100, 500), R("Kook alles samen in een grote pan.", 100, 560, w=700)]
        r, onzeker = structuur.maak_recept(structuur.regels_uit_paginas([{"breedte": 1000, "hoogte": 1400, "regels": regels}]))
        self.assertEqual(onzeker, [{"waar": "ingr", "groep": 0, "index": 1, "woorden": ["½"]}])
        self.assertEqual(r["ingredient_groups"][0]["items"], ["1 ui", "½ l melk"])

    def test_herstel(self):
        for oud, nieuw in [("½ 1 melk", "½ l melk"), ("250 9 bloem", "250 g bloem"), ("2 e1 olie", "2 el olie"), ("1O0 g suiker", "100 g suiker"),
                           ("1 ½ kopje", "1½ kopje"), ("Verwarm de oven op 180 C.", "Verwarm de oven op 180 °C."), ("3 EI Zucker", "3 El Zucker"),
                           ("1 CEuf", "1 Œuf"), ("2 personen", "2 personen")]:
            self.assertEqual(ocr.herstel_tekst(oud), nieuw)


def regel(tekst, y, x0=100, h=30, **extra):
    """Een regel zoals de OCR hem geeft, met een plek per teken (zonder spaties)."""
    xt, x = [], x0
    for c in tekst:
        if c == " ":
            x += 0.3 * h
            continue
        xt.append([x, x + 0.55 * h])
        x += 0.6 * h
    return {"tekst": tekst, "x0": x0, "x1": x, "y0": y, "y1": y + h, "h": h, "score": 0.99, "zwak": [], "x_tekens": xt, **extra}


class Kaders(unittest.TestCase):
    """Zelf aangewezen kaders: controleren, de woorden erin, en de opbouw per rol (zonder OCR)."""

    def test_kaders_controleren(self):
        goed = bestanden.controleer_gebieden([{"foto": 0, "rol": "titel", "x": 0.1, "y": 0.1, "b": 0.95, "h": 0.1}], 1)
        self.assertEqual(goed, [{"foto": 0, "rol": "titel", "x": 0.1, "y": 0.1, "b": 0.9, "h": 0.1}])  # binnen de foto
        for fout in ([], "x", [{"foto": 1, "rol": "titel", "x": 0, "y": 0, "b": 0.5, "h": 0.5}],
                     [{"foto": 0, "rol": "saus", "x": 0, "y": 0, "b": 0.5, "h": 0.5}],
                     [{"foto": 0, "rol": "titel", "x": 0, "y": 0, "b": 0.001, "h": 0.5}],
                     [{"foto": 0, "rol": "titel", "x": "a", "y": 0, "b": 0.5, "h": 0.5}],
                     [{"foto": 0, "rol": "titel", "x": float("nan"), "y": 0, "b": 0.5, "h": 0.5}],
                     [{"foto": True, "rol": "titel", "x": 0, "y": 0, "b": 0.5, "h": 0.5}],
                     [{"foto": 0, "rol": "titel", "x": 0, "y": 0, "b": 0.5, "h": 0.5}] * 25):
            with self.assertRaises(bestanden.BestandFout, msg=repr(fout)[:80]):
                bestanden.controleer_gebieden(fout, 1)

    def test_woorden_in_het_kader(self):
        from recipai import ocr
        # Een regel over twee kolommen: links het ingrediënt, rechts (na een goot) de bereiding
        r = regel("20 g geschaafde amandelen Maak de", 500)
        links = len("20 g geschaafde amandelen".replace(" ", ""))
        midden = r["x_tekens"][links - 1][1]  # einde van "amandelen"
        for p in r["x_tekens"][links:]:       # de goot: "Maak de" schuift 200 px op
            p[0] += 200
            p[1] += 200
        r["x1"] += 200
        # Een ruw kader dat door "amandelen" loopt, geeft toch het hele ingrediënt (en niets van de bereiding)
        uit = ocr.binnen_kader([r], (90, 490, midden - 60, 540))
        self.assertEqual([x["tekst"] for x in uit], ["20 g geschaafde amandelen"])
        # Een kader dat net door het begin loopt: ook het hele ingrediënt
        self.assertEqual(ocr.binnen_kader([r], (140, 490, midden + 20, 540))[0]["tekst"], "20 g geschaafde amandelen")
        # Alleen de bereiding
        self.assertEqual(ocr.binnen_kader([r], (midden + 150, 490, 2000, 540))[0]["tekst"], "Maak de")
        # Verticaal: een regel die maar voor een klein stukje in het kader valt, hoort er niet bij
        self.assertEqual(ocr.binnen_kader([r], (0, 523, 2000, 700)), [])
        self.assertEqual(len(ocr.binnen_kader([r], (0, 510, 2000, 700))), 1)

    def test_opbouw_per_rol(self):
        pagina = lambda regels: structuur.regels_uit_paginas([{"breedte": 1000, "hoogte": 1400, "regels": regels, "uitsnede": True}])  # noqa: E731
        ingr = pagina([regel("800 g champignons", 100), regel("½ rode ui", 140, zwak=[(0, 1)]), regel("Yoghurtmayonaise", 196),
                       regel("1 eierdooier", 236), regel("100-150 ml zonnebloem-,", 276), regel("koolzaad- of druivenpitolie", 316),
                       regel("Zout en peper", 356)])
        stap1 = pagina([regel("Maak de champignons schoon en", 100), regel("snijd ze in plakjes.", 140),
                        regel("Meng de eierdooier met de", 200), regel("mosterd en de azijn tot", 240)])
        stap2 = pagina([regel("een gladde saus. Breng op", 100), regel("smaak met zout.", 140),
                        regel("Rooster de amandelen in", 200), regel("een droge pan.", 240)])
        deel, onzeker, delen = structuur.maak_delen([
            ("titel", pagina([regel("Salade met champig-", 50, h=60), regel("nons", 120, h=60)])),
            ("ingredienten", ingr), ("bereiding", stap1), ("bereiding", stap2),
            ("porties", pagina([regel("Voor 4 personen Bereidingstijd: 15 minuten Kooktijd: 5 minuten", 30)])),
            ("tip", pagina([regel("Lekker met brood.", 30)])),
        ])
        self.assertEqual(deel["title"], "Salade met champignons")
        self.assertEqual(deel["ingredient_groups"], [
            {"name": "", "items": ["800 g champignons", "½ rode ui"]},
            {"name": "Yoghurtmayonaise", "items": ["1 eierdooier", "100-150 ml zonnebloem-, koolzaad- of druivenpitolie", "Zout en peper"]}])
        # de zin loopt door in het tweede kader; daarna een nieuwe stap
        self.assertEqual(deel["instruction_groups"][0]["steps"], [
            "Maak de champignons schoon en snijd ze in plakjes.",
            "Meng de eierdooier met de mosterd en de azijn tot een gladde saus. Breng op smaak met zout.",
            "Rooster de amandelen in een droge pan."])
        self.assertEqual((deel["servings"], deel["prep_min"], deel["cook_min"]), (4, 15, 5))
        self.assertEqual(deel["notes"], "Lekker met brood.")
        self.assertEqual(delen, ["titel", "ingredienten", "bereiding", "porties", "tip"])
        self.assertEqual(onzeker, [{"waar": "ingr", "groep": 0, "index": 1, "woorden": ["½"]}])
        # Alleen een getal of een tijd in een kader: dan is het wat het kader zegt
        deel, _, delen = structuur.maak_delen([("porties", pagina([regel("6", 10)])), ("kooktijd", pagina([regel("1½ uur", 10)])),
                                               ("bereidingstijd", pagina([regel("20 min.", 10)]))])
        self.assertEqual((deel["servings"], deel["cook_min"], deel["prep_min"]), (6, 90, 20))
        self.assertEqual(delen, ["porties", "bereidingstijd", "kooktijd"])
        # Een kader voor de porties pakt geen getal van een tijd
        deel, _, _ = structuur.maak_delen([("porties", pagina([regel("Kooktijd: 5 minuten", 10)]))])
        self.assertEqual((deel.get("servings"), deel.get("cook_min")), (None, 5))


@unittest.skipUnless(OCR, "rapidocr of een lettertype ontbreekt")
class Fotos(unittest.TestCase):
    VERWACHT_INGR = ["1 kg pompoen", "2 uien", "½ tl kaneel", "¼ l slagroom", "1½ el olijfolie", "750 ml groentebouillon",
                     "2 teentjes knoflook (fijngehakt)", "zout en peper"]

    def controleer(self, r):
        self.assertEqual(r["title"], "Romige pompoensoep met geroosterde pitten")
        self.assertEqual((r["servings"], r["total_min"]), (4, 45))
        self.assertEqual(r["ingredient_groups"][0]["items"], self.VERWACHT_INGR)
        stappen = r["instruction_groups"][0]["steps"]
        self.assertEqual(len(stappen), 4, stappen)
        self.assertEqual(stappen[0], "Verwarm de oven voor op 200 °C. Snijd de pompoen in blokjes.")
        self.assertEqual(stappen[3], "Pureer de soep, roer de slagroom erdoor en breng op smaak.")

    def test_foto_twee_kolommen(self):
        r, _onzeker, info = bestanden.lees([("pagina.jpg", kookboekfoto())])
        self.assertEqual(info["soort"], "foto")
        self.controleer(r)

    def test_foto_op_zijn_kant(self):
        r, _, _ = bestanden.lees([("pagina.jpg", kookboekfoto(draai=90, kolommen=False))])
        self.controleer(r)

    def test_zelf_aangewezen_kaders(self):
        W, H = 1700, 2300
        k = lambda rol, x0, y0, x1, y1: {"foto": 0, "rol": rol, "x": x0 / W, "y": y0 / H, "b": (x1 - x0) / W, "h": (y1 - y0) / H}  # noqa: E731
        gebieden = bestanden.controleer_gebieden([
            k("titel", 100, 160, 1500, 360),
            k("ingredienten", 95, 600, 300, 1180),   # ruw: loopt door de langere regels heen
            k("bereiding", 820, 600, 1660, 2150),
            k("porties", 100, 390, 1500, 450),
        ], 1)
        deel, onzeker, info = bestanden.lees_gebieden([("pagina.jpg", kookboekfoto())], gebieden)
        self.assertEqual(deel["title"], "Romige pompoensoep met geroosterde pitten")
        self.assertEqual(deel["ingredient_groups"], [{"name": "", "items": self.VERWACHT_INGR}])
        stappen = deel["instruction_groups"][0]["steps"]
        self.assertEqual(len(stappen), 4)
        self.assertTrue(stappen[0].startswith("Verwarm de oven voor op 200 °C"), stappen[0])
        self.assertEqual((deel["servings"], deel["total_min"]), (4, 45))
        self.assertEqual(info["delen"], ["titel", "ingredienten", "bereiding", "porties"])
        # En op een foto die op zijn kant ligt (je wijst aan op de foto zoals je hem ziet). Een kwartslag tegen de
        # klok in: (x, y) wordt (y, 1700 - x), dus het kader x 95-300, y 600-1180 wordt x 600-1180, y 1400-1605.
        gedraaid = bestanden.controleer_gebieden([{"foto": 0, "rol": "ingredienten", "x": 600 / 2300, "y": 1400 / 1700,
                                                   "b": 580 / 2300, "h": 205 / 1700}], 1)
        deel, _, _ = bestanden.lees_gebieden([("pagina.jpg", kookboekfoto(draai=90))], gedraaid)
        self.assertEqual(deel["ingredient_groups"][0]["items"], self.VERWACHT_INGR)

    def test_gescande_pdf(self):
        if not shutil.which("pdftoppm"):
            self.skipTest("pdftoppm ontbreekt")
        from PIL import Image
        b = io.BytesIO()
        Image.open(io.BytesIO(kookboekfoto())).save(b, "PDF", resolution=200)
        r, _, info = bestanden.lees([("scan.pdf", b.getvalue())])
        self.assertEqual(info["soort"], "pdf")
        self.controleer(r)


@unittest.skipUnless(OCR, "rapidocr of een lettertype ontbreekt")
class Api(unittest.TestCase):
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

    def test_uploaden_en_wachten(self):
        grens = "----recipai" + str(time.time_ns())
        foto = kookboekfoto()
        body = (f"--{grens}\r\nContent-Disposition: form-data; name=\"bestand\"; filename=\"pagina 1.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n").encode() \
            + foto + f"\r\n--{grens}--\r\n".encode()
        req = urllib.request.Request(self.url + "/api/bestand", data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={grens}", "X-RecipAI": "1"})
        with urllib.request.urlopen(req, timeout=30) as res:
            job = json.loads(res.read())["job"]
        stappen = set()
        for _ in range(240):
            with urllib.request.urlopen(f"{self.url}/api/bestand/{job}", timeout=30) as res:
                st = json.loads(res.read())
            if st["status"] in ("klaar", "mislukt"):
                break
            stappen.add(st.get("stap"))
            time.sleep(0.5)
        self.assertEqual(st["status"], "klaar", st)
        self.assertEqual(st["recipe"]["ingredient_groups"][0]["items"], Fotos.VERWACHT_INGR)
        self.assertEqual(st["recipe"]["lang"], "nl")
        self.assertEqual(st["recipe"]["method"], "bestand")
        # Alleen een kader voor de titel: dan komt alleen de titel terug
        gebieden = json.dumps([{"foto": 0, "rol": "titel", "x": 100 / 1700, "y": 160 / 2300, "b": 1400 / 1700, "h": 200 / 2300}])
        body2 = (f"--{grens}\r\nContent-Disposition: form-data; name=\"gebieden\"\r\n\r\n{gebieden}\r\n").encode() + body
        req = urllib.request.Request(self.url + "/api/bestand", data=body2, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={grens}", "X-RecipAI": "1"})
        with urllib.request.urlopen(req, timeout=30) as res:
            job = json.loads(res.read())["job"]
        for _ in range(240):
            with urllib.request.urlopen(f"{self.url}/api/bestand/{job}", timeout=30) as res:
                st = json.loads(res.read())
            if st["status"] in ("klaar", "mislukt"):
                break
            time.sleep(0.5)
        self.assertEqual(st, {"status": "klaar", "deel": {"title": "Romige pompoensoep met geroosterde pitten"}, "delen": ["titel"], "onzeker": []})
        # Kaders die niet kloppen: meteen een duidelijke fout
        slecht = (f"--{grens}\r\nContent-Disposition: form-data; name=\"gebieden\"\r\n\r\n[{{\"foto\": 3, \"rol\": \"titel\"}}]\r\n").encode() + body
        req = urllib.request.Request(self.url + "/api/bestand", data=slecht, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={grens}", "X-RecipAI": "1"})
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(req, timeout=30)
        self.assertEqual((c.exception.code, json.loads(c.exception.read())["error"]), (400, "gebieden_ongeldig"))
        # Zonder het CSRF-teken mag het niet
        req = urllib.request.Request(self.url + "/api/bestand", data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={grens}"})
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(req, timeout=30)
        self.assertEqual(c.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
