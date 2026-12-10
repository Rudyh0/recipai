"""Een recept uit een bestand: foto's van een kookboek (OCR), PDF, Word (.docx en het oude .doc), OpenDocument
(.odt), RTF, gewone tekst en opgeslagen webpagina's. Alles op je eigen server, zonder diensten van derden.

Foto's en gescande PDF's gaan door de OCR (ocr.py); bij een PDF met tekst lezen we de tekst met zijn plek op de
pagina (pdftotext van Poppler), zodat kolommen en kopjes net zo herkend worden als op een foto. Word en
OpenDocument geven kopjes, opsommingen en genummerde lijsten mee. structuur.py maakt er een recept van.

Lezen duurt bij foto's een paar seconden per pagina; dat loopt op de achtergrond (Bestandtaken), en de app
vraagt de stand op.
"""
import io
import os
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

from . import ocr, structuur
from .extract import clean_line, extract_recipe, page_text, parse_html

MAX_BESTANDEN = 12
MAX_PDF_PAGINAS = 20
MAX_XML = 25 * 1024 * 1024
FOTO = {"jpeg", "png", "webp", "gif", "bmp", "tiff", "heic"}


class BestandFout(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------- welk soort bestand?

def soort(naam, data):
    """Op inhoud (de eerste bytes), niet op naam: een .jpg die eigenlijk een PDF is, wordt als PDF gelezen."""
    kop = data[:16]
    if kop.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if kop.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if kop[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if kop[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if kop[:2] == b"BM":
        return "bmp"
    if kop[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif"):
        return "heic"
    if kop.startswith(b"%PDF"):
        return "pdf"
    if kop.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                namen = set(z.namelist())
                if "word/document.xml" in namen:
                    return "docx"
                if "content.xml" in namen:
                    return "odt"
        except zipfile.BadZipFile:
            return None
        return None
    if kop.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "doc"
    begin = data[:2048].lstrip().lower()
    if begin.startswith(b"{\\rtf"):
        return "rtf"
    if begin.startswith((b"<!doctype html", b"<html")) or b"<html" in begin[:600]:
        return "html"
    ext = os.path.splitext(naam or "")[1].lower()
    if ext in (".txt", ".md", ".text", "") or _tekst(data) is not None:
        return "tekst" if _tekst(data) is not None else None
    return None


def _tekst(data):
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if data.startswith(bom):
            try:
                return data[len(bom):].decode(codec)
            except UnicodeDecodeError:
                return None
    try:
        t = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            t = data.decode("cp1252")
        except UnicodeDecodeError:
            return None
    # binaire rommel is geen tekst
    raar = sum(1 for c in t[:4000] if ord(c) < 32 and c not in "\n\r\t\f")
    return t if raar <= 2 else None


def _veilige_xml(raw):
    if len(raw) > MAX_XML:
        raise BestandFout("bestand_te_groot")
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        raise BestandFout("bestand_onleesbaar")  # Word en OpenDocument hebben dat nooit nodig
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise BestandFout("bestand_onleesbaar") from e


# --------------------------------------------------------------------------- Word (.docx)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_nummering(z):
    """numId -> {niveau: "bullet" | "decimal" | ...}"""
    try:
        root = _veilige_xml(z.read("word/numbering.xml"))
    except KeyError:
        return {}
    abstract = {}
    for a in root.iter(f"{W}abstractNum"):
        niveaus = {}
        for lvl in a.iter(f"{W}lvl"):
            fmt = lvl.find(f"{W}numFmt")
            niveaus[lvl.get(f"{W}ilvl")] = fmt.get(f"{W}val") if fmt is not None else "decimal"
        abstract[a.get(f"{W}abstractNumId")] = niveaus
    uit = {}
    for n in root.iter(f"{W}num"):
        ref = n.find(f"{W}abstractNumId")
        if ref is not None:
            uit[n.get(f"{W}numId")] = abstract.get(ref.get(f"{W}val"), {})
    return uit


def _docx_stijlen(z):
    """styleId -> naam (Word gebruikt in een Nederlandse versie "Kop1" als id, maar de naam is "heading 1")."""
    try:
        root = _veilige_xml(z.read("word/styles.xml"))
    except KeyError:
        return {}
    uit = {}
    for s in root.iter(f"{W}style"):
        naam = s.find(f"{W}name")
        uit[s.get(f"{W}styleId")] = (naam.get(f"{W}val") if naam is not None else s.get(f"{W}styleId") or "").lower()
    return uit


def regels_docx(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
            raise BestandFout("bestand_te_groot")  # zip-bom
        root = _veilige_xml(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError) as e:
        raise BestandFout("bestand_onleesbaar") from e
    nummering = _docx_nummering(z)
    stijlen = _docx_stijlen(z)
    body = root.find(f"{W}body")
    if body is None:
        return []
    uit = []

    def tekst_van(el):
        stukken = []
        for n in el.iter():
            if n.tag == f"{W}t" and n.text:
                stukken.append(n.text)
            elif n.tag in (f"{W}tab",):
                stukken.append(" ")
            elif n.tag in (f"{W}br", f"{W}cr"):
                stukken.append("\n")
        return "".join(stukken)

    def alinea(p):
        ppr = p.find(f"{W}pPr")
        stijl = ""
        lijst = None
        if ppr is not None:
            ps = ppr.find(f"{W}pStyle")
            if ps is not None:
                stijl = stijlen.get(ps.get(f"{W}val"), ps.get(f"{W}val") or "").lower()
            num = ppr.find(f"{W}numPr")
            if num is not None:
                nid = num.find(f"{W}numId")
                lvl = num.find(f"{W}ilvl")
                fmt = nummering.get(nid.get(f"{W}val") if nid is not None else "", {}).get(lvl.get(f"{W}val") if lvl is not None else "0", "decimal")
                if nid is not None and nid.get(f"{W}val") != "0":
                    lijst = "opsomming" if fmt in ("bullet", "none") else "nummer"
        if not lijst and re.search(r"list bullet|lijstopsommingsteken|opsomming", stijl):
            lijst = "opsomming"
        elif not lijst and re.search(r"list number|lijstnummering", stijl):
            lijst = "nummer"
        kop = None
        if re.search(r"^title$|^titel$", stijl):
            kop = "titel"
        elif re.search(r"heading|kop|überschrift|titre", stijl):
            kop = "kop"
        for i, regel in enumerate(tekst_van(p).split("\n")):
            regel = clean_line(regel)
            if regel:
                uit.append({"tekst": regel, "kop": kop, "lijst": lijst if i == 0 else None, "alinea": i == 0})

    for el in body:
        if el.tag == f"{W}p":
            alinea(el)
        elif el.tag == f"{W}tbl":
            # Een tabel (vaak hoeveelheid | ingrediënt): elke rij één regel
            for tr in el.iter(f"{W}tr"):
                cellen = [clean_line(tekst_van(tc)) for tc in tr.iter(f"{W}tc")]
                regel = " ".join(c for c in cellen if c)
                if regel:
                    uit.append({"tekst": regel, "kop": None, "lijst": "opsomming" if len(cellen) <= 3 else None, "alinea": True})
    return uit


# --------------------------------------------------------------------------- OpenDocument (.odt)

TXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
STY = "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"


def regels_odt(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        root = _veilige_xml(z.read("content.xml"))
    except (zipfile.BadZipFile, KeyError) as e:
        raise BestandFout("bestand_onleesbaar") from e
    genummerd = set()
    for ls in root.iter(f"{TXT}list-style"):
        if ls.find(f"{TXT}list-level-style-number") is not None:
            genummerd.add(ls.get(f"{STY}name"))
    uit = []

    def tekst_van(el):
        stukken = [el.text or ""]
        for k in el:
            if k.tag == f"{TXT}s":
                stukken.append(" " * int(k.get(f"{TXT}c") or 1))
            elif k.tag == f"{TXT}tab":
                stukken.append(" ")
            elif k.tag == f"{TXT}line-break":
                stukken.append("\n")
            else:
                stukken.append(tekst_van(k))
            stukken.append(k.tail or "")
        return "".join(stukken)

    def loop(el, lijst=None):
        for k in el:
            if k.tag == f"{TXT}h":
                t = clean_line(tekst_van(k))
                if t:
                    uit.append({"tekst": t, "kop": "titel" if k.get(f"{TXT}outline-level") == "1" and not uit else "kop", "lijst": None, "alinea": True})
            elif k.tag == f"{TXT}p":
                for i, regel in enumerate(tekst_van(k).split("\n")):
                    regel = clean_line(regel)
                    if regel:
                        stijl = (k.get(f"{TXT}style-name") or "").lower()
                        uit.append({"tekst": regel, "kop": "titel" if stijl == "title" else None, "lijst": lijst if i == 0 else None, "alinea": i == 0})
            elif k.tag == f"{TXT}list":
                naam = k.get(f"{TXT}style-name")
                loop(k, "nummer" if naam in genummerd else "opsomming")
            elif k.tag in (f"{TXT}list-item", f"{TXT}section") or k.tag.endswith("}body") or k.tag.endswith("}text"):
                loop(k, lijst)
            elif k.tag.endswith("}table"):
                for rij in k.iter("{urn:oasis:names:tc:opendocument:xmlns:table:1.0}table-row"):
                    cellen = [clean_line(tekst_van(c)) for c in rij]
                    regel = " ".join(c for c in cellen if c)
                    if regel:
                        uit.append({"tekst": regel, "kop": None, "lijst": "opsomming", "alinea": True})
    loop(root)
    return uit


# --------------------------------------------------------------------------- oude Word (.doc), RTF en tekst

def regels_doc(data):
    if not shutil.which("antiword"):
        raise BestandFout("doc_niet")
    with tempfile.NamedTemporaryFile(suffix=".doc") as f:
        f.write(data)
        f.flush()
        try:
            r = subprocess.run(["antiword", "-w", "0", "-m", "UTF-8.txt", f.name], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired as e:
            raise BestandFout("bestand_onleesbaar") from e
    if r.returncode != 0:
        raise BestandFout("bestand_onleesbaar")
    return regels_tekst(r.stdout.decode("utf-8", "replace"))


def rtf_naar_tekst(rtf):
    """Eenvoudig: alinea's, speciale tekens (\\'e9, \\u233?) en groepen die geen tekst zijn overslaan."""
    uit, stapel, overslaan = [], [], False
    i, n = 0, len(rtf)
    codering = "cp1252"
    while i < n:
        c = rtf[i]
        if c == "{":
            stapel.append(overslaan)
            i += 1
            if rtf.startswith("\\*", i) or re.match(r"\\(?:fonttbl|colortbl|stylesheet|info|pict|object|header|footer|themedata|datastore|latentstyles|listtable|listoverridetable|rsidtbl|generator|xmlnstbl)\b", rtf[i:i + 30]):
                overslaan = True
            continue
        if c == "}":
            overslaan = stapel.pop() if stapel else False
            i += 1
            continue
        if c == "\\":
            m = re.match(r"\\([a-z]+)(-?\d+)? ?|\\'([0-9a-f]{2})|\\(.)", rtf[i:i + 40], re.I)
            if not m:
                i += 1
                continue
            i += len(m.group(0))
            if overslaan:
                continue
            woord, getal, hexa, teken = m.group(1), m.group(2), m.group(3), m.group(4)
            if hexa:
                uit.append(bytes([int(hexa, 16)]).decode(codering, "replace"))
            elif woord in ("par", "line", "row"):
                uit.append("\n")
            elif woord == "tab" or woord == "cell":
                uit.append(" ")
            elif woord == "u" and getal:
                v = int(getal)
                uit.append(chr(v + 65536 if v < 0 else v))
                if i < n and rtf[i] == "?":
                    i += 1
            elif woord == "ansicpg" and getal:
                codering = f"cp{getal}"
            elif teken in ("\\", "{", "}"):
                uit.append(teken)
            elif teken == "~":
                uit.append(" ")
            continue
        if c in "\r\n":
            i += 1
            continue
        if not overslaan:
            uit.append(c)
        i += 1
    return "".join(uit)


def regels_tekst(tekst):
    """Platte tekst: elke regel een regel; een lege regel ervoor = nieuwe alinea."""
    uit = []
    leeg = True
    for raw in tekst.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        t = clean_line(raw)
        if not t:
            leeg = True
            continue
        lijst = "opsomming" if re.match(r"^\s*[-•*▪·◦]\s+", raw) else ("nummer" if re.match(r"^\s*\d{1,2}[.)]\s+\S", raw) else None)
        kop = "kop" if re.match(r"^#{1,4}\s", raw) else None
        uit.append({"tekst": re.sub(r"^#{1,4}\s*", "", t), "kop": kop, "lijst": lijst, "alinea": leeg})
        leeg = False
    return uit


# --------------------------------------------------------------------------- PDF

def _pdf_tekstpaginas(data):
    """Tekst met plek per regel (pdftotext -bbox-layout). None als Poppler er niet is."""
    if not shutil.which("pdftotext"):
        return None
    with tempfile.TemporaryDirectory() as d:
        pad = os.path.join(d, "in.pdf")
        open(pad, "wb").write(data)
        try:
            r = subprocess.run(["pdftotext", "-bbox-layout", "-l", str(MAX_PDF_PAGINAS), "-enc", "UTF-8", pad, "-"],
                               capture_output=True, timeout=90)
        except subprocess.TimeoutExpired as e:
            raise BestandFout("bestand_onleesbaar") from e
    if r.returncode != 0:
        if b"Incorrect password" in r.stderr or b"encrypted" in r.stderr.lower():
            raise BestandFout("pdf_beveiligd")
        raise BestandFout("bestand_onleesbaar")
    xml = re.sub(rb"<!DOCTYPE[^>]*>", b"", r.stdout)
    xml = re.sub(rb'xmlns="[^"]+"', b"", xml, count=1)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise BestandFout("bestand_onleesbaar") from e
    paginas = []
    schaal = 3.0  # punten -> ongeveer pixels bij 216 dpi, in dezelfde orde als een foto
    for page in root.iter("page"):
        regels = []
        for line in page.iter("line"):
            woorden = [w.text or "" for w in line.iter("word")]
            tekst = clean_line(" ".join(woorden))
            if not tekst:
                continue
            x0, y0, x1, y1 = (float(line.get(k, 0)) * schaal for k in ("xMin", "yMin", "xMax", "yMax"))
            regels.append({"tekst": tekst, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "h": y1 - y0, "score": 1.0, "zwak": []})
        paginas.append({"breedte": float(page.get("width", 0)) * schaal, "hoogte": float(page.get("height", 0)) * schaal, "regels": regels})
    return paginas


def _pdf_beelden(data, van, tot):
    """Gescande pagina's als PNG (300 dpi)."""
    if not shutil.which("pdftoppm"):
        raise BestandFout("pdf_niet")
    with tempfile.TemporaryDirectory() as d:
        pad = os.path.join(d, "in.pdf")
        open(pad, "wb").write(data)
        try:
            subprocess.run(["pdftoppm", "-r", "300", "-png", "-f", str(van), "-l", str(tot), pad, os.path.join(d, "p")],
                           capture_output=True, timeout=300, check=True)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
            raise BestandFout("bestand_onleesbaar") from e
        return [open(os.path.join(d, f), "rb").read() for f in sorted(os.listdir(d)) if f.startswith("p") and f.endswith(".png")]


# --------------------------------------------------------------------------- alles bij elkaar

def lees(bestanden, voortgang=None):
    """bestanden: [(naam, bytes)]. Geeft (recept, onzeker, info). Gooit BestandFout of ocr.OcrFout."""
    def meld(tekst, **kw):
        if voortgang:
            voortgang(tekst, **kw)

    if not bestanden:
        raise BestandFout("geen_bestand")
    if len(bestanden) > MAX_BESTANDEN:
        raise BestandFout("te_veel_bestanden")
    soorten = [(naam, data, soort(naam, data)) for naam, data in bestanden]
    for _naam, _data, s in soorten:
        if s is None:
            raise BestandFout("bestand_soort")
        if s == "heic":
            raise BestandFout("heic")
    fotos = [(n, d) for n, d, s in soorten if s in FOTO]
    info = {"soort": "foto" if fotos and len(fotos) == len(soorten) else soorten[0][2], "paginas": 0}
    titel_standaard = os.path.splitext(os.path.basename(soorten[0][0] or ""))[0].replace("_", " ").strip()

    # Een opgeslagen webpagina: dezelfde uitlezer als bij een link
    if len(soorten) == 1 and soorten[0][2] == "html":
        html = _tekst(soorten[0][1]) or ""
        r, root, _meta = extract_recipe(html, "")
        if r:
            return r, [], info
        regels = regels_tekst(page_text(root))
        recept, onzeker = structuur.maak_recept(regels, standaard_titel=titel_standaard)
        if not recept:
            raise BestandFout("geen_recept")
        return recept, onzeker, info

    paginas = []  # met plek (foto's, PDF)
    platte = []   # zonder plek (Word, tekst)
    ocr_nodig = [(n, d) for n, d in fotos]
    for naam, data, s in soorten:
        if s in FOTO:
            continue
        if s == "pdf":
            meld("pdf")
            tekst_paginas = _pdf_tekstpaginas(data)
            if tekst_paginas is None:
                raise BestandFout("pdf_niet")
            # Pagina's met (bijna) geen tekst zijn scans: die gaan door de OCR
            for i, p in enumerate(tekst_paginas):
                tekens = sum(len(r["tekst"]) for r in p["regels"])
                if tekens >= 40:
                    paginas.append(p)
                else:
                    for beeld in _pdf_beelden(data, i + 1, i + 1):
                        ocr_nodig.append((f"{naam} p{i + 1}", beeld))
        elif s == "docx":
            platte += regels_docx(data)
        elif s == "odt":
            platte += regels_odt(data)
        elif s == "doc":
            platte += regels_doc(data)
        elif s == "rtf":
            platte += regels_tekst(rtf_naar_tekst((_tekst(data) or data.decode("latin-1", "replace"))))
        elif s == "tekst":
            platte += regels_tekst(_tekst(data) or "")
        elif s == "html":
            platte += regels_tekst(page_text(parse_html(_tekst(data) or "")))
    if ocr_nodig:
        if not ocr.beschikbaar():
            raise BestandFout("ocr_niet")
        for i, (naam, data) in enumerate(ocr_nodig, 1):
            meld("pagina", pagina=i, van=len(ocr_nodig))
            paginas.append(ocr.lees_pagina(data))
    info["paginas"] = len(paginas) + (1 if platte else 0)
    meld("opbouwen")
    regels = structuur.regels_uit_paginas(paginas) if paginas else []
    regels += platte
    if not regels:
        raise BestandFout("geen_tekst")
    recept, onzeker = structuur.maak_recept(regels, standaard_titel=titel_standaard)
    if not recept:
        raise BestandFout("geen_recept")
    return recept, onzeker, info


MAX_KADERS = 24


def controleer_gebieden(ruw, aantal_bestanden):
    """De kaders die je op de foto's aanwees, gecontroleerd: [{"foto", "rol", "x", "y", "b", "h"}] (als deel van
    de foto, 0-1). Gooit BestandFout("gebieden_ongeldig")."""
    if not isinstance(ruw, list) or not 1 <= len(ruw) <= MAX_KADERS:
        raise BestandFout("gebieden_ongeldig")
    uit = []
    for g in ruw:
        if not isinstance(g, dict) or g.get("rol") not in structuur.ROLLEN:
            raise BestandFout("gebieden_ongeldig")
        foto = g.get("foto")
        if not isinstance(foto, int) or isinstance(foto, bool) or not 0 <= foto < aantal_bestanden:
            raise BestandFout("gebieden_ongeldig")
        try:
            x, y, b, h = (float(g[k]) for k in ("x", "y", "b", "h"))
        except (KeyError, TypeError, ValueError) as e:
            raise BestandFout("gebieden_ongeldig") from e
        if not all(v == v and -0.01 <= v <= 1.01 for v in (x, y, b, h)):  # v == v: geen NaN
            raise BestandFout("gebieden_ongeldig")
        x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
        b, h = min(b, 1.0 - x), min(h, 1.0 - y)
        if b < 0.004 or h < 0.004:
            raise BestandFout("gebieden_ongeldig")
        uit.append({"foto": foto, "rol": g["rol"], "x": x, "y": y, "b": b, "h": h})
    return uit


def lees_gebieden(bestanden, gebieden, voortgang=None):
    """Alleen de kaders lezen die je zelf op de foto's aanwees. Geeft (deel, onzeker, info): deel is een stuk van
    een recept met alleen wat de kaders opleveren; info["delen"] zegt welke rollen dat zijn."""
    if not ocr.beschikbaar():
        raise BestandFout("ocr_niet")
    for naam, data in bestanden:
        s = soort(naam, data)
        if s == "heic":
            raise BestandFout("heic")
        if s not in FOTO:
            raise BestandFout("bestand_soort")
    beelden, kaders = {}, []
    for n, g in enumerate(gebieden, 1):
        if voortgang:
            voortgang("kader", pagina=n, van=len(gebieden))
        i = g["foto"]
        if i not in beelden:
            foto = ocr.laad(bestanden[i][1])
            beelden[i] = (*ocr.lees_voor_kaders(foto), foto.shape)
        gelezen, T, vorm = beelden[i]
        pagina = ocr.kader_uit(gelezen, T, vorm, (g["x"], g["y"], g["b"], g["h"]))
        kaders.append((g["rol"], structuur.regels_uit_paginas([pagina])))
    if voortgang:
        voortgang("opbouwen")
    deel, onzeker, delen = structuur.maak_delen(kaders)
    if not delen:
        raise BestandFout("geen_tekst")
    return deel, onzeker, {"soort": "foto", "paginas": len(beelden), "delen": delen}


class Bestandtaken:
    """Het lezen van bestanden op de achtergrond, één tegelijk (OCR gebruikt alle processorkernen)."""

    BEWAAR = 30 * 60

    def __init__(self):
        self.taken = {}
        self.lock = threading.Lock()
        self.wachtrij = queue.Queue()
        threading.Thread(target=self._werk, daemon=True, name="bestandtaken").start()

    def start(self, bestanden, gebieden=None):
        tid = secrets.token_urlsafe(12)
        with self.lock:
            self._opruimen()
            wachtend = sum(1 for t in self.taken.values() if t["status"] in ("wacht", "bezig"))
            if wachtend >= 8:
                raise BestandFout("te_druk")
            self.taken[tid] = {"status": "wacht", "stap": "wacht", "pagina": 0, "van": 0, "t": time.time()}
        self.wachtrij.put((tid, bestanden, gebieden))
        return tid

    def stand(self, tid):
        with self.lock:
            t = self.taken.get(tid)
            return dict(t) if t else None

    def _opruimen(self):
        nu = time.time()
        for k in [k for k, v in self.taken.items() if nu - v["t"] > self.BEWAAR]:
            del self.taken[k]

    def _werk(self):
        while True:
            tid, bestanden, gebieden = self.wachtrij.get()

            def voortgang(stap, pagina=0, van=0, _tid=tid):
                with self.lock:
                    if _tid in self.taken:
                        self.taken[_tid].update({"status": "bezig", "stap": stap, "pagina": pagina, "van": van})

            voortgang("start")
            try:
                if gebieden:
                    deel, onzeker, info = lees_gebieden(bestanden, gebieden, voortgang)
                    uit = {"status": "klaar", "deel": deel, "onzeker": onzeker, "info": info}
                else:
                    recept, onzeker, info = lees(bestanden, voortgang)
                    uit = {"status": "klaar", "recipe": recept, "onzeker": onzeker, "info": info}
            except (BestandFout, ocr.OcrFout) as e:
                uit = {"status": "mislukt", "error": e.code}
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                uit = {"status": "mislukt", "error": "bestand_onleesbaar", "_fout": repr(e)[:200]}
            with self.lock:
                if tid in self.taken:
                    self.taken[tid].update(uit)
                    self.taken[tid]["t"] = time.time()
