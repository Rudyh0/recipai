"""Foto's van kookboekpagina's lezen (OCR), helemaal op je eigen server: geen dienst van derden.

Het lezen zelf doet PP-OCR (de modellen van PaddleOCR, via RapidOCR op onnxruntime). Daaromheen:

1. Het beeld goed neerzetten: de draaiing uit de foto (EXIF), de bladzijde zoeken en rechttrekken (perspectief),
   en de belichting egaal maken (schaduw van je hand of van de rug van het boek).
2. Staat de pagina op zijn kant (de meeste tekstregels staan rechtop), dan een kwartslag draaien en opnieuw.
3. Breuken nakijken. Een breukteken (½ ¼ ¾ ⅓ ⅔ ⅛) is klein en lijkt op elkaar, en daar vergist OCR zich het
   vaakst; juist bij hoeveelheden mag dat niet. Daarom wordt elk breukteken (en elk twijfelachtig cijfer) apart
   uitgesneden: teller, breukstreep en noemer worden los gevonden en de cijfers los gelezen.
4. Wat dan nog twijfelachtig is (lage zekerheid), wordt gemarkeerd, zodat je het in de app naast de foto
   controleert.

Geeft per pagina tekstregels met hun plek op de pagina; structuur.py maakt daar een recept van.
"""
import io
import math
import re
import threading

_ENGINE = None
_LOCK = threading.Lock()

BREUKEN = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "⅛": (1, 8), "⅜": (3, 8), "⅝": (5, 8),
           "⅞": (7, 8), "⅕": (1, 5), "⅖": (2, 5), "⅗": (3, 5), "⅘": (4, 5), "⅙": (1, 6), "⅚": (5, 6)}
BREUK_TEKEN = {v: k for k, v in BREUKEN.items()}
TWIJFEL = 0.80  # tekens met minder zekerheid worden gemarkeerd


class OcrFout(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def beschikbaar():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import rapidocr  # noqa: F401
        return True
    except Exception:  # noqa: BLE001  (ook een kapotte installatie telt als "niet beschikbaar")
        return False


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr import RapidOCR
        _ENGINE = RapidOCR(params={
            "Global.log_level": "error",
            "Global.return_word_box": True,
            "Global.return_single_char_box": True,
            "Global.max_side_len": 3000,
            "Global.text_score": 0.3,  # liever een twijfelachtige regel (gemarkeerd) dan een regel kwijt
            "Det.box_thresh": 0.5,
            "Det.unclip_ratio": 1.7,
            "Rec.rec_batch_num": 12,
        })
    return _ENGINE


# --------------------------------------------------------------------------- beeld

def laad(data):
    """Bytes van een foto -> BGR-beeld (numpy), rechtop volgens de EXIF-gegevens."""
    import numpy as np
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 80_000_000
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise OcrFout("bestand_onleesbaar") from e
    if im.width < 200 or im.height < 200:
        raise OcrFout("foto_te_klein")
    return np.ascontiguousarray(np.array(im)[:, :, ::-1])


def _orden(p):
    import numpy as np
    p = np.array(p, dtype=np.float32).reshape(4, 2)
    s, d = p.sum(1), np.diff(p, axis=1).ravel()
    return np.float32([p[np.argmin(s)], p[np.argmin(d)], p[np.argmax(s)], p[np.argmax(d)]])


def pagina_vinden(img, met_omrekening=False):
    """De bladzijde zoeken en rechttrekken. None als er geen duidelijke is (een scan, of een foto van zo dichtbij
    dat de randen buiten beeld vallen). Met met_omrekening: (bladzijde, M), met M de 3x3-matrix van de foto naar de
    rechtgetrokken bladzijde (of (None, None)).

    Twee manieren om de rand te vinden (licht tegen donker, en harde lijnen); een schaduw over de pagina kan de
    eerste in de war brengen. Een kandidaat telt alleen als er (bijna) geen tekst buiten valt, en dan wint de
    grootste: zo wordt er nooit een stuk tekst afgesneden."""
    import cv2
    import numpy as np
    h, w = img.shape[:2]
    schaal = 1000 / max(h, w)
    klein = cv2.resize(img, (int(w * schaal), int(h * schaal)), interpolation=cv2.INTER_AREA)
    kgrijs = cv2.cvtColor(klein, cv2.COLOR_BGR2GRAY)
    grijs = cv2.GaussianBlur(kgrijs, (5, 5), 0)
    # tekstachtige pixels: kleine donkere details (black-hat)
    tekst = (cv2.morphologyEx(kgrijs, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))) > 40).astype(np.uint8)
    totaal = max(1, int(tekst.sum()))
    opp_beeld = klein.shape[0] * klein.shape[1]
    kandidaten = []
    for methode in ("licht", "lijnen"):
        if methode == "licht":
            _, mask = cv2.threshold(grijs, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        else:
            mask = cv2.dilate(cv2.Canny(grijs, 40, 120), np.ones((5, 5), np.uint8))
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:5]:
            opp = cv2.contourArea(c)
            if opp < 0.2 * opp_beeld:
                break
            if opp > 0.97 * opp_beeld:
                continue  # dat is de hele foto
            peri = cv2.arcLength(c, True)
            for eps in (0.02, 0.03, 0.05):
                ap = cv2.approxPolyDP(c, eps * peri, True)
                if len(ap) == 4 and cv2.isContourConvex(ap):
                    binnen = np.zeros_like(tekst)
                    cv2.fillConvexPoly(binnen, ap.reshape(4, 2), 1)
                    buiten = int((tekst * (1 - binnen)).sum())
                    if buiten <= 0.02 * totaal:
                        kandidaten.append((cv2.contourArea(ap), ap))
                    break
    if not kandidaten:
        return (None, None) if met_omrekening else None
    beste = _orden(max(kandidaten, key=lambda k: k[0])[1]) / schaal
    tl, tr, br, bl = beste
    breedte = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    hoogte = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if breedte < 300 or hoogte < 300:
        return (None, None) if met_omrekening else None
    M = cv2.getPerspectiveTransform(beste, np.float32([[0, 0], [breedte, 0], [breedte, hoogte], [0, hoogte]]))
    pag = cv2.warpPerspective(img, M, (breedte, hoogte), flags=cv2.INTER_CUBIC)
    return (pag, M) if met_omrekening else pag


def vlak_licht(img):
    """Egale belichting: deel door een zeer vage versie van zichzelf (haalt schaduwen en verloop weg)."""
    import cv2
    grijs = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    achter = cv2.GaussianBlur(grijs, (0, 0), max(15, grijs.shape[1] / 60))
    return cv2.divide(grijs, achter, scale=235)


def voorbewerk(img, met_omrekening=False):
    """Bladzijde rechttrekken, belichting egaal, en een maat waarop de tekst goed te lezen is. Met met_omrekening:
    (beeld, T), met T de 3x3-matrix van een punt op de foto naar hetzelfde punt in het voorbewerkte beeld."""
    import cv2
    import numpy as np
    pag, M = pagina_vinden(img, met_omrekening=True)
    if pag is None:
        pag, M = img, np.eye(3)
    vlak = vlak_licht(pag)
    h, w = vlak.shape[:2]
    lang = max(h, w)
    f = 1.0
    if lang < 1800:
        f = 2200 / lang
        vlak = cv2.resize(vlak, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
    elif lang > 3400:
        f = 3200 / lang
        vlak = cv2.resize(vlak, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)
    if met_omrekening:
        return vlak, np.diag([f, f, 1.0]) @ M
    return vlak


# --------------------------------------------------------------------------- lezen

def _vak(box):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))


def _lees(grijs):
    """OCR op een grijs beeld. Geeft regels: {tekst, x0, y0, x1, y1, score, tekens: [(teken, score, vak)]}"""
    import cv2
    beeld = cv2.cvtColor(grijs, cv2.COLOR_GRAY2BGR) if grijs.ndim == 2 else grijs
    with _LOCK:
        res = _engine()(beeld, use_det=True, use_cls=True, use_rec=True)
    regels = []
    if res is None or res.boxes is None:
        return regels
    woorden = res.word_results or [()] * len(res.txts)
    for box, tekst, score, tekens in zip(res.boxes, res.txts, res.scores, woorden):
        x0, y0, x1, y1 = _vak(box)
        tk = [(c, float(s), _vak(b)) for c, s, b in (tekens or []) if c]
        regels.append({"tekst": tekst, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "score": float(score), "tekens": tk,
                       "poly": [list(map(float, p)) for p in box]})
    return regels


def _staand(regels):
    """Staan de meeste tekstvakken rechtop (de foto ligt op zijn kant)?"""
    lang = [r for r in regels if len(r["tekst"]) >= 4]
    if len(lang) < 3:
        return False
    staand = sum(1 for r in lang if (r["y1"] - r["y0"]) > 1.6 * (r["x1"] - r["x0"]))
    return staand > 0.6 * len(lang)


def _rec(img):
    """Alleen herkennen (zonder zoeken) op een klein uitsnijdsel: (tekst, zekerheid)."""
    with _LOCK:
        res = _engine()(img, use_det=False, use_cls=False, use_rec=True)
    if res is None or not res.txts:
        return "", 0.0
    return res.txts[0], float(res.scores[0])


def _cijfer(bin_inkt, vak):
    """Lees één los cijfer (teller of noemer van een breuk)."""
    import cv2
    import numpy as np
    x0, y0, x1, y1 = vak
    stuk = bin_inkt[y0:y1, x0:x1]
    if stuk.size == 0:
        return None, 0.0
    hgt = y1 - y0
    pad = max(4, int(hgt * 0.45))
    stuk = cv2.copyMakeBorder(stuk, pad, pad, pad * 2, pad * 2, cv2.BORDER_CONSTANT, value=0)
    f = 48 / stuk.shape[0]
    stuk = cv2.resize(stuk, (max(8, int(stuk.shape[1] * f)), 48), interpolation=cv2.INTER_CUBIC)
    beeld = cv2.cvtColor(255 - stuk, cv2.COLOR_GRAY2BGR)
    tekst, score = _rec(np.ascontiguousarray(beeld))
    tekst = tekst.strip().replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1").replace("S", "5")
    if re.fullmatch(r"\d", tekst):
        return int(tekst), score
    return None, score


def controleer_breuk(grijs, vak, regelhoogte):
    """Snijd een breukteken uit en lees teller en noemer los. Geeft (teller, noemer, zekerheid) of None.

    Een breukteken bestaat uit drie stukjes inkt: een klein cijfer linksboven, een schuine streep, en een klein
    cijfer rechtsonder. Die zoeken we op vorm en plek, niet via de tekstherkenning."""
    import cv2
    x0, y0, x1, y1 = vak
    H = max(8.0, regelhoogte)
    # ruim uitsnijden: de tekenvakjes van de herkenning zijn grof
    cx = (x0 + x1) / 2
    ax0 = int(max(0, cx - 0.95 * H))
    ax1 = int(min(grijs.shape[1], cx + 0.95 * H))
    ay0 = int(max(0, y0 - 0.12 * H))
    ay1 = int(min(grijs.shape[0], y1 + 0.12 * H))
    if ax1 - ax0 < 6 or ay1 - ay0 < 6:
        return None
    stuk = grijs[ay0:ay1, ax0:ax1]
    if stuk.ndim == 3:
        stuk = cv2.cvtColor(stuk, cv2.COLOR_BGR2GRAY)
    _, inkt = cv2.threshold(stuk, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(inkt, 8)
    hh = inkt.shape[0]
    delen = []
    for i in range(1, n):
        x, y, w, h_, opp = stats[i]
        if opp < max(4, 0.002 * hh * hh):
            continue
        delen.append({"x0": x, "y0": y, "x1": x + w, "y1": y + h_, "w": w, "h": h_, "cx": x + w / 2, "cy": y + h_ / 2, "opp": opp, "i": i})
    if len(delen) < 3:
        return None
    # Kandidaat-breukstrepen: schuin (inkt linksonder en rechtsboven), ongeveer zo hoog als een gewoon cijfer.
    # Teller en noemer worden gemeten ten opzichte van de streep zelf: kleine cijfers linksboven en rechtsonder,
    # ongeveer even groot. Een gewone schuine streep (zoals in "110g/3¾") heeft dat niet.
    midden = (ax1 - ax0) / 2
    maxh = max(d["h"] for d in delen)
    kandidaten = []
    for s in delen:
        sh = s["h"]
        if sh < 0.45 * maxh or not (0.2 * sh <= s["w"] <= 1.1 * sh) or abs(s["cx"] - midden) > 0.8 * H:
            continue
        masker = (lab[s["y0"]:s["y1"], s["x0"]:s["x1"]] == s["i"])
        hs, ws = masker.shape
        if not (masker[int(hs * 0.7):, : max(1, int(ws * 0.45))].any() and masker[: max(1, int(hs * 0.3)), int(ws * 0.55):].any()):
            continue
        # Teller en noemer raken de streep bijna (in een breukteken staan ze er dicht tegenaan)
        klein = lambda d, sh=sh: 0.3 * sh <= d["h"] <= 0.75 * sh  # noqa: E731
        teller = [d for d in delen if d is not s and klein(d) and d["cy"] < s["cy"] and d["x1"] <= s["cx"] + 0.3 * sh
                  and d["x1"] >= s["x0"] - 0.2 * sh and d["y0"] <= s["y0"] + 0.3 * sh]
        noemer = [d for d in delen if d is not s and klein(d) and d["cy"] > s["cy"] and d["x0"] >= s["cx"] - 0.3 * sh
                  and d["x0"] <= s["x1"] + 0.2 * sh and d["y1"] >= s["y1"] - 0.3 * sh]
        if teller and noemer:
            kandidaten.append((abs(s["cx"] - midden), s, teller, noemer))
    if not kandidaten:
        return _breuk_als_geheel(inkt, delen, vak, ax0, ay0, H, grijs)
    ref = max(d["h"] for d in delen)

    def omvat(lijst, s):
        # het cijfer dat het dichtst bij de streep staat (bij "1½" staat de 1 er ook links van)
        lijst = sorted(lijst, key=lambda d: abs(d["cx"] - s["cx"]))
        d = lijst[0]
        groep = [x for x in lijst if abs(x["cy"] - d["cy"]) < 0.3 * s["h"] and abs(x["cx"] - d["cx"]) < 0.5 * s["h"]]
        return (min(x["x0"] for x in groep), min(x["y0"] for x in groep), max(x["x1"] for x in groep), max(x["y1"] for x in groep))

    for _afstand, s, teller, noemer in sorted(kandidaten, key=lambda k: k[0]):
        tv, nv = omvat(teller, s), omvat(noemer, s)
        if abs((tv[3] - tv[1]) - (nv[3] - nv[1])) > 0.25 * s["h"]:
            continue  # teller en noemer zijn bij een breukteken ongeveer even groot
        if max(tv[2], s["x1"], nv[2]) - min(tv[0], s["x0"], nv[0]) > 1.45 * s["h"]:
            continue  # te breed voor één breukteken
        t, ts = _cijfer(inkt, tv)
        nm, ns = _cijfer(inkt, nv)
        if t is None or nm is None or (t, nm) not in BREUK_TEKEN:
            continue
        gx0 = ax0 + min(tv[0], s["x0"], nv[0])
        gx1 = ax0 + max(tv[2], s["x1"], nv[2])
        gy0 = ay0 + min(tv[1], s["y0"], nv[1])
        gy1 = ay0 + max(tv[3], s["y1"], nv[3])
        return t, nm, min(ts, ns), (float(gx0), float(gy0), float(gx1), float(gy1))
    del ref
    return _breuk_als_geheel(inkt, delen, vak, ax0, ay0, H, grijs)


def _breuk_als_geheel(inkt, delen, vak, ax0, ay0, H, grijs=None):
    """Soms is een breukteken één aaneengesloten klodder (de cijfers raken de streep). Dan lezen we het teken in
    zijn geheel, los en groot, op twee groottes; alleen als beide keren dezelfde breuk eruit komt, geldt het."""
    import cv2
    import numpy as np
    vx0, vx1 = vak[0] - ax0, vak[2] - ax0
    maxh = max(d["h"] for d in delen)
    groot = [d for d in delen if d["h"] >= 0.55 * maxh and d["x1"] > vx0 - 0.1 * H and d["x0"] < vx1 + 0.1 * H]
    if not groot:
        return None
    d = max(groot, key=lambda x: min(x["x1"], vx1) - max(x["x0"], vx0))
    if not (0.45 * d["h"] <= d["w"] <= 1.3 * d["h"]):
        return None
    # losse stukjes die binnen dezelfde breedte vallen (een noemer die de streep net niet raakt)
    bij = [x for x in delen if x is d or (x["x0"] >= d["x0"] - 0.1 * d["h"] and x["x1"] <= d["x1"] + 0.25 * d["h"] and x["h"] < d["h"])]
    x0 = min(x["x0"] for x in bij)
    y0 = min(x["y0"] for x in bij)
    x1 = max(x["x1"] for x in bij)
    y1 = max(x["y1"] for x in bij)
    stuk = inkt[y0:y1, x0:x1]
    # Een paar keer lezen (verschillende groottes, zwart-wit en grijs): de breuk die het vaakst terugkomt, telt,
    # mits minstens twee lezingen het eens zijn en geen enkele lezing een andere breuk ziet.
    grijs_stuk = 255 - stuk if grijs is None else grijs[ay0 + y0:ay0 + y1, ax0 + x0:ax0 + x1]
    stemmen = {}
    for bron, hoogte in ((stuk, 48), (stuk, 64), (grijs_stuk, 64), (grijs_stuk, 96), (grijs_stuk, 128)):
        f = hoogte / max(1, bron.shape[0])
        beeld = cv2.resize(bron, (max(8, int(bron.shape[1] * f)), hoogte), interpolation=cv2.INTER_CUBIC)
        if bron is stuk:
            beeld = 255 - cv2.copyMakeBorder(beeld, 12, 12, 24, 24, cv2.BORDER_CONSTANT, value=0)
        else:
            beeld = cv2.copyMakeBorder(beeld, 12, 12, 24, 24, cv2.BORDER_CONSTANT, value=255)
        tekst, score = _rec(np.ascontiguousarray(cv2.cvtColor(beeld, cv2.COLOR_GRAY2BGR)))
        tekst = tekst.strip().replace(" ", "")
        m = re.fullmatch(r"(\d)[/⁄](\d)", tekst)
        breuk = (int(m.group(1)), int(m.group(2))) if m else BREUKEN.get(tekst)
        if breuk in BREUK_TEKEN and score >= 0.6:
            stemmen.setdefault(breuk, []).append(score)
    if len(stemmen) != 1:
        return None
    (t, n), scores = next(iter(stemmen.items()))
    if len(scores) >= 2:
        zeker = min(0.95, sum(scores) / len(scores))
        return t, n, zeker, (float(ax0 + x0), float(ay0 + y0), float(ax0 + x1), float(ay0 + y1))
    return None


# --------------------------------------------------------------------------- nakijken

_ZWAK_CIJFER = set("0123456789")


def _herstel_breuken(grijs, regel):
    """Elk breukteken, en elk twijfelachtig cijfer dat een breukteken kan zijn, los nakijken. Alle tekens die de
    herkenning binnen één breukteken zag ("1/22", "/22", "½2") worden dat ene teken."""
    tekens = regel["tekens"]
    if not tekens:
        return regel
    hoogte = regel["y1"] - regel["y0"]
    marge = 0.06 * hoogte
    midden = lambda v: (v[0] + v[2]) / 2  # noqa: E731
    nieuw = []
    i = 0
    veranderd = False
    while i < len(tekens):
        c, sc, vak = tekens[i]
        verdacht = c in BREUKEN or c in "/%" or (sc < 0.9 and not c.isalpha())
        if not verdacht:
            nieuw.append(tekens[i])
            i += 1
            continue
        uit = controleer_breuk(grijs, vak, hoogte)
        if not uit:
            if c in BREUKEN:
                nieuw.append((c, min(sc, 0.5), vak))  # niet na te kijken: laten controleren
            else:
                nieuw.append(tekens[i])
            i += 1
            continue
        tl, nm, zeker, G = uit
        if not (G[0] - marge <= midden(vak) <= G[2] + marge):
            nieuw.append(tekens[i])  # dit teken staat naast een breukteken, niet erin (de 1 van "1½")
            i += 1
            continue
        weg = []
        while nieuw and G[0] - marge <= midden(nieuw[-1][2]) <= G[2] + marge:
            weg.insert(0, nieuw.pop())
        j = i + 1
        while j < len(tekens) and midden(tekens[j][2]) <= G[2] + marge:
            j += 1
        teken = BREUK_TEKEN[(tl, nm)]
        oud = "".join(x[0] for x in weg + tekens[i:j])
        nieuw.append((teken, min(0.99, max(0.86, zeker)), G))
        if oud != teken:
            veranderd = True
        i = j
    if veranderd:
        regel["_oud"] = tekens
        regel["tekst"] = _tekst_uit_tekens(regel, nieuw)
        regel["tekens"] = nieuw
    return regel


def _tekst_uit_tekens(regel, tekens):
    """De tekst van een regel opnieuw opbouwen na het verbeteren van tekens, met de spaties van het origineel."""
    oud = regel["tekst"]
    oude_tekens = regel.get("_oud") or []
    # Elk oud teken hoort bij een plek in de oude tekst (de tekens zelf hebben geen spaties)
    plek, j = [], 0
    for c, _s, _v in oude_tekens:
        k = oud.find(c, j)
        if k < 0:
            plek = None
            break
        plek.append(k)
        j = k + len(c)
    if plek is None or len(plek) != len(oude_tekens):
        return "".join(c for c, _s, _v in tekens)
    # Welke oude tekens zijn vervangen door welk nieuw teken? (op plek in de regel)
    uit, i = [], 0
    vorig_eind = 0
    for c, _s, vak in tekens:
        # de oude tekens die binnen dit vak vallen
        rand = 0.06 * (vak[3] - vak[1])
        binnen = [n for n, (_c, _s2, v2) in enumerate(oude_tekens) if n >= i and vak[0] - rand <= (v2[0] + v2[2]) / 2 <= vak[2] + rand]
        if not binnen:
            continue
        begin = plek[binnen[0]]
        eind = plek[binnen[-1]] + len(oude_tekens[binnen[-1]][0])
        uit.append(oud[vorig_eind:begin])
        uit.append(c)
        vorig_eind = eind
        i = binnen[-1] + 1
    uit.append(oud[vorig_eind:])
    return "".join(uit)


# Bekende vergissingen in hoeveelheden en maten, alleen op plekken waar ze vrijwel zeker zijn
_MAAT = r"(?:\d+(?:[.,]\d+)?|[½¼¾⅓⅔⅛⅜⅝⅞]|\d+[½¼¾⅓⅔⅛]|\d+/\d+)"
_EENHEID_FOUT = [
    (re.compile(rf"^(\s*{_MAAT})\s+1(?=\s+[a-zà-ÿ])"), r"\1 l"),         # "½ 1 melk" -> "½ l melk"
    (re.compile(r"^(\s*\d*[½¼¾⅓⅔⅛])1(?=\s+[a-zà-ÿ])"), r"\1 l"),           # "¼1 slagroom" -> "¼ l slagroom"
    (re.compile(rf"^(\s*{_MAAT})\s*(?:e1|eI|e\|)(?=\s)"), r"\1 el"),
    (re.compile(rf"^(\s*{_MAAT})\s*(?:t1|tI|t\|)(?=\s)"), r"\1 tl"),
    (re.compile(rf"^(\s*{_MAAT})\s*(?:d1|dI)(?=\s)"), r"\1 dl"),
    (re.compile(rf"^(\s*{_MAAT})\s*(?:m1|mI)(?=\s)"), r"\1 ml"),
    (re.compile(rf"^(\s*{_MAAT})\s*(?:c1|cI)(?=\s)"), r"\1 cl"),
    (re.compile(rf"^(\s*{_MAAT})\s*(?:k9|kq)(?=\s)"), r"\1 kg"),
    (re.compile(rf"^(\s*{_MAAT})\s+9(?=\s+[a-zà-ÿ]{{3,}})"), r"\1 g"),     # "250 9 bloem"
    (re.compile(rf"^(\s*{_MAAT})(9)(?=\s+[a-zà-ÿ]{{3,}})"), r"\1 g"),
    (re.compile(r"(?<=\d)[Oo](?=\d|\s*(?:g|gr|ml|cl|dl|kg|l)\b)"), "0"),   # "1O0 g"
    (re.compile(r"(?<=\s)[Oo](?=\d)|^[Oo](?=[.,]\d)"), "0"),
    (re.compile(rf"^(\s*{_MAAT})(el|tl)(?=\s)"), r"\1 \2"),                    # "1el" -> "1 el" ("250g" blijft zoals in het boek)
    (re.compile(r"(?<=[a-zà-ÿ])-(?=(?:of|en|and|or|und|oder|ou|et)\s)"), "- "),  # "koolzaad-of" -> "koolzaad- of"
    (re.compile(r"(?<=[\s:(])[lI](?=\d)"), "1"),                               # "Bereidingstijd: I5 minuten"
    (re.compile(r"(?<=[:\s])S(?=\s?m[il1][mn])"), "5"),                         # "Kooktijd: Smimuten"
    (re.compile(r"(?<=\d)[lI](?=\d)"), "1"),                                 # "1l0"
    (re.compile(r"^[lI](?=\d|\s*(?:\d|[½¼¾⅓⅔]))"), "1"),
    (re.compile(r"(?<=\d)\s*[°º]\s*[cC]\b"), " °C"),
    (re.compile(r"(?<![\d.,])(\d{2,3})\s?([CF])(?=[\s.,;)]|$)"), r"\1 °\2"),     # "op 180 C" (graadteken weggevallen)
    (re.compile(r"\b(\d)\s+([½¼¾⅓⅔⅛])"), r"\1\2"),                        # "1 ½" -> "1½"
    (re.compile(r"(?<![\d/.,])(\d)(1/[2-8]|2/[3-8]|3/[4-8]|[4-7]/8)(?![\d/])"), r"\1 \2"),  # "11/2" -> "1 1/2"
    (re.compile(rf"^(\s*{_MAAT})\s*(?:EI|E1|E\|)(?=\s)"), r"\1 El"),     # Duits: Esslöffel
    (re.compile(rf"^(\s*{_MAAT})\s*(?:TI|T1)(?=\s)"), r"\1 Tl"),
    (re.compile(r"(?<=\s)(EI|E1)(?=\s+[A-ZÄÖÜ][a-zäöüß]{3,})"), "El"),     # "1.5 El EI Olivenöl"
    (re.compile(r"\bCE(?=u[a-zé]|ill|il\b|nolog|uvre)"), "Œ"),              # Frans: "CEuf" -> "Œuf"
    (re.compile(r"\bce(?=uf|ufs|ur\b|uvre)"), "œ"),
]


def herstel_tekst(tekst):
    """Vaste, veilige verbeteringen in een regel (hoeveelheden en maten)."""
    for re_, vervang in _EENHEID_FOUT:
        tekst = re_.sub(vervang, tekst)
    tekst = tekst.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff").replace("’", "'").replace("‘", "'")
    return tekst


def zwakke_plekken(regel):
    """Welke stukken van de regel zijn twijfelachtig? [(begin, eind)] in de tekst."""
    tekst = regel["tekst"]
    tekens = regel["tekens"]
    if not tekens:
        return [(0, len(tekst))] if regel["score"] < TWIJFEL else []
    uit = []
    j = 0
    for c, s, _v in tekens:
        k = tekst.find(c, j)
        if k < 0:
            continue
        if s < TWIJFEL:
            uit.append((k, k + len(c)))
        j = k + len(c)
    # Wat nooit klopt, ook als de herkenning zeker was: een breukteken met een streep of cijfer eraan vast
    # ("1/½2", "½2"), of een breuk met een onmogelijke noemer ("1/22").
    for m in re.finditer(r"\d*/[½¼¾⅓⅔⅛⅜⅝⅞]\d*|[½¼¾⅓⅔⅛⅜⅝⅞]\d+|[½¼¾⅓⅔⅛⅜⅝⅞]/|\b\d/(?:0|[1-9]\d)\b", tekst):
        uit.append((m.start(), m.end()))
    uit.sort()
    # aaneensluitend maken en uitbreiden tot hele woorden
    woorden = []
    for b, e in uit:
        while b > 0 and not tekst[b - 1].isspace():
            b -= 1
        while e < len(tekst) and not tekst[e].isspace():
            e += 1
        if woorden and b <= woorden[-1][1]:
            woorden[-1] = (woorden[-1][0], max(e, woorden[-1][1]))
        else:
            woorden.append((b, e))
    return woorden


def _lees_rechtop(grijs):
    """Lezen, en een kwartslag draaien als de foto op zijn kant ligt (de kant met de meeste zekerheid).
    Geeft (grijs beeld, regels, R) met R de 3x3-matrix van het beeld vóór naar ná het draaien."""
    import cv2
    import numpy as np
    regels = _lees(grijs)
    if not _staand(regels):
        return grijs, regels, np.eye(3)
    h, w = grijs.shape[:2]
    opties = []
    for draai, R in ((cv2.ROTATE_90_CLOCKWISE, np.array([[0, -1, h - 1], [1, 0, 0], [0, 0, 1]], float)),
                     (cv2.ROTATE_90_COUNTERCLOCKWISE, np.array([[0, 1, 0], [-1, 0, w - 1], [0, 0, 1]], float))):
        g2 = cv2.rotate(grijs, draai)
        r2 = _lees(g2)
        opties.append((sum(r["score"] * len(r["tekst"]) for r in r2), g2, r2, R))
    _, grijs, regels, R = max(opties, key=lambda x: x[0])
    return grijs, regels, R


def lees_ruw(data, voortgang=None):
    """Rechtzetten en lezen (het zware deel). Geeft (grijs beeld, regels van de herkenning)."""
    img = laad(data)
    if voortgang:
        voortgang("rechtzetten")
    grijs = voorbewerk(img)
    if voortgang:
        voortgang("lezen")
    grijs, regels, _R = _lees_rechtop(grijs)
    return grijs, regels


# Een breukteken vooraan een ingrediënt dat de herkenning als letters las ("Vs rode ui", "/s rode ui"): vrijwel
# zeker ½ (of ¼), maar het blijft gemarkeerd om na te kijken.
_BREUK_GOK = [(re.compile(r"^(?:/s|/2|/z|Vs|V2|Vz|1/s|1/z)(?=\s+[a-zà-ÿ])"), "½"),
              (re.compile(r"^(?:/4|V4)(?=\s+[a-zà-ÿ])"), "¼")]


def nabewerk(grijs, regels):
    """Breuken nakijken, vaste verbeteringen, twijfel markeren."""
    uit = []
    for r in regels:
        r = _herstel_breuken(grijs, dict(r))
        gok = False
        for re_, teken in _BREUK_GOK:
            if re_.match(r["tekst"].strip()):
                r["tekst"] = re_.sub(teken, r["tekst"].strip(), count=1)
                gok = True
                break
        r["tekst"] = herstel_tekst(r["tekst"]).strip()
        if not r["tekst"]:
            continue
        zwak = zwakke_plekken(r)
        if gok and not (zwak and zwak[0][0] == 0):
            zwak = [(0, len(r["tekst"].split()[0]))] + zwak
        regel = {"tekst": r["tekst"], "x0": r["x0"], "y0": r["y0"], "x1": r["x1"], "y1": r["y1"],
                 "h": r["y1"] - r["y0"], "score": r["score"], "zwak": zwak}
        # Een scheve regel (gebogen bladzijde): de echte letterhoogte en de hoogte links en rechts
        poly = r.get("poly")
        if poly and len(poly) == 4:
            (ax, ay), (bx, by), (cx_, cy_), (dx, dy) = poly
            links = math.hypot(dx - ax, dy - ay)
            rechts = math.hypot(cx_ - bx, cy_ - by)
            if links > 0 and rechts > 0:
                regel["h"] = (links + rechts) / 2
                regel["yl"] = (ay + dy) / 2
                regel["yr"] = (by + cy_) / 2
        # Waar elk teken staat (zonder spaties), om een regel die over twee kolommen loopt te kunnen splitsen
        if r["tekens"] and sum(1 for c in r["tekst"] if not c.isspace()) == sum(len(c) for c, _s, _v in r["tekens"]):
            regel["x_tekens"] = [[round(v[0], 1), round(v[2], 1)] for c, _s, v in r["tekens"] for _ in c]
        uit.append(regel)
    return {"breedte": int(grijs.shape[1]), "hoogte": int(grijs.shape[0]), "regels": uit}


def lees_pagina(data, voortgang=None):
    """Lees één foto. Geeft {"breedte", "hoogte", "regels": [{tekst, x0, y0, x1, y1, h, score, zwak}]}."""
    grijs, regels = lees_ruw(data, voortgang)
    if voortgang:
        voortgang("nakijken")
    return nabewerk(grijs, regels)


# --------------------------------------------------------------------------- een aangewezen stuk van een foto

def _knip(r, kx0, kx1):
    """Alleen de woorden van een regel die in het kader staan (horizontaal). Een woord telt als het grotendeels
    binnen het kader staat. Woorden ernaast horen er ook bij zolang er geen kolomgoot tussen zit: een kader dat
    ruw getekend is (net door "200 g" of "amandelen"), geeft zo toch de hele regel van die kolom. None als er
    niets overblijft."""
    tekst = r["tekst"]
    xt = r.get("x_tekens")
    woorden = [(m.start(), m.end()) for m in re.finditer(r"\S+", tekst)]
    if not woorden:
        return None
    if not xt or len(xt) != sum(e - b for b, e in woorden):
        ov = min(r["x1"], kx1) - max(r["x0"], kx0)
        return r if ov >= 0.5 * max(1.0, r["x1"] - r["x0"]) else None
    plek, i = [], 0
    for b, e in woorden:
        plek.append((xt[i][0], xt[i + e - b - 1][1], i))
        i += e - b
    h = r.get("h") or (r["y1"] - r["y0"])
    houd = [kx0 <= (wx0 + wx1) / 2 <= kx1 for wx0, wx1, _ in plek]
    if not any(houd):
        return None
    for richting in (1, -1):  # aanvullen naar rechts en naar links
        rij = range(len(plek)) if richting == 1 else range(len(plek) - 1, -1, -1)
        for n in rij:
            buur = n - richting
            if houd[n] or not (0 <= buur < len(plek)) or not houd[buur]:
                continue
            (_a0, a1, _), (b0, _b1, _) = sorted([plek[buur], plek[n]])
            if b0 - a1 < 1.2 * h:
                houd[n] = True
    delen, nieuw_xt, zwak, x0, x1 = [], [], [], None, None
    oud_zwak = r.get("zwak") or []
    pos = 0
    for (b, e), (wx0, wx1, ti), ja in zip(woorden, plek, houd):
        if not ja:
            continue
        if delen:
            pos += 1
        if any(zb < e and ze > b for zb, ze in oud_zwak):
            zwak.append((pos, pos + e - b))
        delen.append(tekst[b:e])
        nieuw_xt += xt[ti:ti + e - b]
        x0 = wx0 if x0 is None else min(x0, wx0)
        x1 = wx1 if x1 is None else max(x1, wx1)
        pos += e - b
    return {**r, "tekst": " ".join(delen), "x0": x0, "x1": x1, "x_tekens": nieuw_xt, "zwak": zwak}


def binnen_kader(regels, k):
    """De regels (of stukken ervan) die in het kader (x0, y0, x1, y1) staan. Een regel telt verticaal mee als
    minstens 40% van zijn hoogte erin valt: een kader dat net door een regel loopt, is ruw getekend."""
    kx0, ky0, kx1, ky1 = k
    uit = []
    for r in regels:
        hoog = max(1.0, r["y1"] - r["y0"])
        if min(r["y1"], ky1) - max(r["y0"], ky0) < 0.4 * hoog:
            continue
        marge = 0.3 * (r.get("h") or hoog)
        if r["x0"] >= kx0 - marge and r["x1"] <= kx1 + marge:
            uit.append(r)
            continue
        stuk = _knip(r, kx0, kx1)
        if stuk and stuk["tekst"].strip():
            uit.append(stuk)
    return uit


def lees_voor_kaders(img):
    """Een foto lezen zoals de automatische modus (rechttrekken, lezen, nakijken), om er daarna de kaders uit te
    halen die je zelf aanwees. Eén keer per foto. Geeft (pagina, T), met T de 3x3-matrix van een punt op de foto
    naar hetzelfde punt op de gelezen pagina."""
    beeld, T = voorbewerk(img, met_omrekening=True)
    beeld, regels, R = _lees_rechtop(beeld)
    return nabewerk(beeld, regels), R @ T


def kader_uit(pagina, T, foto_vorm, kader):
    """Wat er op de gelezen pagina in een kader staat dat je op de foto aanwees. kader: (x, y, breedte, hoogte)
    als deel van de foto (0-1). Geeft een pagina {"breedte", "hoogte", "regels", "uitsnede": True}."""
    import cv2
    import numpy as np
    H, W = foto_vorm[:2]
    x, y, b, h = kader
    hoeken = np.float32([[[x * W, y * H]], [[(x + b) * W, y * H]], [[(x + b) * W, (y + h) * H]], [[x * W, (y + h) * H]]])
    p = cv2.perspectiveTransform(hoeken, np.asarray(T, dtype=np.float64)).reshape(4, 2)
    k = (float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))
    return {"breedte": pagina["breedte"], "hoogte": pagina["hoogte"], "regels": binnen_kader(pagina["regels"], k),
            "uitsnede": True}


def warm():
    """Het model alvast laden (eerste keer duurt een paar seconden)."""
    if beschikbaar():
        _engine()


def _test():  # pragma: no cover - handmatig: python3 -m recipai.ocr foto.jpg
    import sys
    for pad in sys.argv[1:]:
        uit = lees_pagina(open(pad, "rb").read())
        for r in uit["regels"]:
            print(f"{r['score']:.2f} {r['tekst']}" + (f"   ?{r['zwak']}" if r["zwak"] else ""))
    return math.nan


if __name__ == "__main__":  # pragma: no cover
    _test()
