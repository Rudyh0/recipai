"""Van tekstregels (uit een foto, PDF of Word-bestand) naar een recept: titel, porties, tijden, ingrediënten (met
kopjes als "Voor de saus") en stappen.

Uit een foto of PDF weten we ook wáár elke regel staat en hoe groot de letters zijn. Dat helpt veel: de titel is de
grootste tekst bovenaan, kolommen (ingrediënten links, bereiding rechts) worden apart gelezen, en een witregel of
inspringing begint een nieuwe stap. Uit Word weten we welke alinea een kopje, opsomming of genummerde lijst is.

Elke regel heeft: tekst, en eventueel x0, y0, x1, y1, h (plek en letterhoogte), pagina, score en zwak (stukken
tekst waar de OCR twijfelde), kop (stijl was een kopje), lijst ("opsomming" of "nummer").
"""
import re
import statistics

from .extract import ING_RE, OTHER_RE, STEP_RE, clean, clean_line, finalize, getal_los, is_usable

# --------------------------------------------------------------------------- herkennen van regels

_GETAL = r"(?:\d+(?:[.,]\d+)?|[½¼¾⅓⅔⅛⅜⅝⅞]|\d+\s?[½¼¾⅓⅔⅛⅜⅝⅞]|\d+\s*/\s*\d+|\d+\s+\d+/\d+)"
_TELWOORDEN = (r"een|één|twee|drie|vier|vijf|zes|half|halve|anderhalve|enkele|wat|snufje|scheutje|mespuntje|handje|"
               r"a|an|one|two|three|four|five|six|half|some|pinch|dash|handful|ein|eine|zwei|drei|vier|un|une|deux|trois|"
               r"quatre|une pincée|une poignée")
_EENHEDEN = (r"g|gr|gram|grams|kg|kilo|mg|ml|cl|dl|l|liter|liters|el|eetlepels?|tl|theelepels?|kopjes?|cups?|tbsp|tsp|"
             r"tablespoons?|teaspoons?|oz|ounces?|lbs?|pounds?|EL|TL|Essl\.?|Teel\.?|Prise|c\. à soupe|c\. à café|cuil\.|"
             r"blik(?:je)?s?|pak(?:je)?s?|zak(?:je)?s?|teentjes?|tenen|stuks?|bos(?:je)?s?|takjes?|plakjes?|cm|cloves?|cans?|"
             r"stengels?|blaadjes?|snufjes?|scheutjes?|handjes?|potjes?|bakjes?|pieces?|slices?|sprigs?|bunch(?:es)?")
_HOEVEEL = re.compile(rf"^\s*(?:[-•*▪·◦–]\s*)?(?:ca\.?\s*|±\s*|about\s+|ongeveer\s+)?(?:{_GETAL}(?:\s*(?:-|–|tot|to|à)\s*{_GETAL})?"
                      rf"(?:\s*(?:{_EENHEDEN})\b)?|(?:{_TELWOORDEN})\b)", re.I)
_EENHEID_IN = re.compile(rf"\b{_GETAL}\s*(?:{_EENHEDEN})\b", re.I)
_OPSOMMING = re.compile(r"^\s*(?:[-*–]\s+|[•▪·◦●○■□☐]\s*)")
_STAPNUMMER = re.compile(r"^\s*(?:(?:stap|step|schritt|étape|paso|passo)\s*)?(\d{1,2})\s*[.):\-–]?\s+(?=\S)", re.I)
_STAPNUMMER_STRIKT = re.compile(r"^\s*(?:(?:stap|step|schritt|étape|paso|passo)\s*(\d{1,2})\s*[.):\-–]?|(\d{1,2})\s*[.)])\s+(?=\S)", re.I)
_PORTIES = re.compile(
    r"(?:\b(?:voor|serves|makes|feeds|yield|yields|für|pour|para|per|porties?|portionen|personen|persons?|servings)\b[:\s]*"
    r"(\d{1,3})(?:\s*(?:-|–|à|tot|to)\s*\d{1,3})?\s*(?:personen|persoon|pers\.?|porties?|people|servings?|portionen|personnes?|"
    r"stuks?|pieces?|cookies|koekjes|pancakes|pannenkoeken)?\b"
    r"|^\s*(\d{1,3})\s*(?:-|–|à|tot)?\s*\d{0,3}\s*(?:personen|persoon|pers\.|porties|servings|people|portionen|personnes|portions)\b)",
    re.I)
_TIJD = re.compile(
    r"(?P<soort>bereidings?tijd|bereiden|voorbereiding(?:stijd)?|voorbereiden|kooktijd|oventijd|baktijd|wachttijd|totale? tijd|"
    r"totaal|tijd|prep(?:aration)?(?: time)?|cook(?:ing)?(?: time)?|bake(?:ing)?(?: time)?|total(?: time)?|ready in|"
    r"zubereitung(?:szeit)?|vorbereitung|kochzeit|backzeit|gesamtzeit|temps de pr[ée]paration|pr[ée]paration|cuisson|temps total)"
    r"\s*[:\-–]?\s*(?:ca\.?\s*)?(?P<getal>\d{1,3})(?:\s*(?:-|–|à|tot)\s*\d{1,3})?\s*(?P<eenheid>min(?:uten|utes|uut|\.)?|minuten|m[il1][mn]u?t?\w{0,3}|uur|u\b|hours?|hrs?|h\b|std|stunden?|heures?)"
    r"(?:\s*(?:en|and|und|et)?\s*(?P<extra>\d{1,2})\s*min(?:uten|utes|\.)?)?",
    re.I)
_NOTITIE = re.compile(r"^\s*(?:tips?|tip van|notes?|opmerking(?:en)?|let op|variatie|variant|variation|hinweis|astuce|conseil|"
                      r"serveertip|bewaartip|bewaren|storage|make ahead|vooraf te maken)\b[:\s]?", re.I)
_ZIN = re.compile(r"[a-zà-ÿ]{3,}[^.!?]*[.!?]$")


def _woorden(t):
    return len(t.split())


def lijkt_ingredient(t):
    t = t.strip()
    if not t or len(t) > 160:
        return False
    if _HOEVEEL.match(t) and not re.match(r"^\s*\d{1,2}\s*[.)]\s+[A-ZÀ-Ý][a-zà-ÿ]+\s+\w+\s+\w+", t):
        # "Een frisse salade om zo te eten of als bijgerecht." begint met een telwoord, maar is een zin
        if not re.match(r"^\s*[\d½¼¾⅓⅔]", t) and _woorden(t) >= 8 and re.search(r"[.!?]$", t):
            return False
        return True
    if _EENHEID_IN.search(t) and _woorden(t) <= 12:
        return True
    return False


def lijkt_stap(t):
    t = t.strip()
    return _woorden(t) >= 7 or bool(_ZIN.search(t)) and _woorden(t) >= 4


def is_kop_ingr(t):
    t = t.strip().rstrip(":：")
    return len(t) < 50 and bool(ING_RE.search(t)) and _woorden(t) <= 6


def is_kop_stap(t):
    t = t.strip().rstrip(":：")
    return len(t) < 50 and bool(STEP_RE.search(t)) and _woorden(t) <= 6


def is_kop_notitie(t):
    return len(t) < 60 and bool(_NOTITIE.match(t)) and (_woorden(t) <= 4 or t.strip().endswith(":"))


def porties_uit(t):
    m = _PORTIES.search(t)
    if not m:
        return None
    n = int(m.group(1) or m.group(2))
    return n if 1 <= n <= 200 else None


def tijden_uit(t):
    """{"prep_min", "cook_min", "total_min"} uit regels als "Bereidingstijd: 30 min · Oventijd: 1 uur"."""
    uit = {}
    for m in _TIJD.finditer(t):
        n = int(m.group("getal"))
        e = m.group("eenheid").lower()
        if e.startswith(("u", "h", "std", "stu")):
            n *= 60
        if m.group("extra"):
            n += int(m.group("extra"))
        s = m.group("soort").lower()
        if re.match(r"bereidings?tijd", s) and re.search(r"kooktijd|oventijd|baktijd", t, re.I):
            uit.setdefault("prep_min", n)  # "Bereidingstijd: 15 min · Kooktijd: 5 min"
        elif re.match(r"voorbereid|prep|vorbereit|pr[ée]paration(?! time)", s) and "temps de" not in s:
            uit.setdefault("prep_min", n)
        elif re.match(r"kook|oven|bak|cook|bake|koch|back|cuisson", s):
            uit["cook_min"] = uit.get("cook_min", 0) + n
        else:
            uit.setdefault("total_min", n)
    return uit


def is_meta_regel(t):
    """Alleen porties en/of tijden (en die halen we eruit)."""
    rest = _TIJD.sub(" ", t)
    rest = _PORTIES.sub(" ", rest)
    rest = re.sub(r"[\W\d_]+", " ", rest).strip()
    return (bool(_TIJD.search(t)) or bool(_PORTIES.search(t))) and _woorden(rest) <= 3


# --------------------------------------------------------------------------- geometrie: blokken en regels

def _mediaan(xs, standaard=1.0):
    xs = [x for x in xs if x]
    return statistics.median(xs) if xs else standaard


def _samenvoegen_op_regel(vakken):
    """Vakken op dezelfde hoogte (en dicht bij elkaar) worden één regel: "250 g" ... "bloem" in een tabel."""
    links_y = lambda r: r.get("yl", (r["y0"] + r["y1"]) / 2)  # noqa: E731
    rechts_y = lambda r: r.get("yr", (r["y0"] + r["y1"]) / 2)  # noqa: E731
    # Losse opsommingstekens (•) horen bij de tekst er direct rechts van, op dezelfde hoogte
    tekens = [v for v in vakken if re.fullmatch(r"[•·▪◦●○■□☐*\-–]", v["tekst"].strip())]
    if tekens:
        rest = [v for v in vakken if v not in tekens]
        for b in tekens:
            cy = (b["y0"] + b["y1"]) / 2
            kandidaten = [v for v in rest if v["x0"] >= b["x1"] - 2 and v["x0"] - b["x1"] < 3 * v["h"] and abs(links_y(v) - cy) < 0.6 * v["h"]]
            if kandidaten:
                doel = min(kandidaten, key=lambda v: v["x0"])
                doel["tekst"] = "• " + doel["tekst"].lstrip("•· ")
                doel["x0"] = min(doel["x0"], b["x0"])
                doel["zwak"] = [(x + 2, y + 2) for x, y in doel.get("zwak") or []]
                doel.pop("x_tekens", None)
            else:
                rest.append(b)
        vakken = rest
    vakken = sorted(vakken, key=lambda r: (links_y(r), r["x0"]))
    regels = []
    for v in vakken:
        plek = None
        for r in regels[-4:]:
            hoogte = max(r["h"], v["h"])
            # Op dezelfde regel: het rechtse stuk begint waar het linkse ophoudt (ook als de regel scheef loopt).
            # Stukken die elkaar in de breedte overlappen, staan op verschillende regels.
            if v["x0"] >= r["x1"] - 0.5 * hoogte:
                verschil = abs(links_y(v) - rechts_y(r))
            elif v["x1"] <= r["x0"] + 0.5 * hoogte:
                verschil = abs(rechts_y(v) - links_y(r))
            else:
                continue
            if verschil < 0.45 * hoogte and v["x0"] < r["x1"] + 6 * hoogte and r["x0"] < v["x1"] + 6 * hoogte:
                plek = r
                break
        if plek is None:
            regels.append({**v, "delen": [v]})
        else:
            plek["delen"].append(v)
            if v["x0"] >= plek["x0"]:
                plek["yr"] = rechts_y(v)
            else:
                plek["yl"] = links_y(v)
            plek["x0"], plek["x1"] = min(plek["x0"], v["x0"]), max(plek["x1"], v["x1"])
            plek["y0"], plek["y1"] = min(plek["y0"], v["y0"]), max(plek["y1"], v["y1"])
    for r in regels:
        delen = sorted(r["delen"], key=lambda v: v["x0"])
        r["tekst"] = " ".join(d["tekst"] for d in delen)
        r["h"] = _mediaan([d["h"] for d in delen], r["h"])
        r["score"] = min(d.get("score", 1.0) for d in delen)
        r["zwak_woorden"] = [w for d in delen for w in _zwakke_woorden(d)]
        del r["delen"]
    return sorted(regels, key=lambda r: (links_y(r), r["x0"]))


def _zwakke_woorden(regel):
    t = regel.get("tekst", "")
    return [t[b:e] for b, e in regel.get("zwak") or [] if t[b:e].strip()]


def _goot(vakken):
    """Een verticale strook zonder tekst die het stuk in twee kolommen deelt: (grens) of None."""
    if len(vakken) < 4:
        return None
    x0 = min(v["x0"] for v in vakken)
    x1 = max(v["x1"] for v in vakken)
    breedte = max(1.0, x1 - x0)
    h = _mediaan([v["h"] for v in vakken], 20)
    stappen = 400
    bezet = [0] * (stappen + 1)
    for v in vakken:
        a = int((v["x0"] - x0) / breedte * stappen)
        b = int((v["x1"] - x0) / breedte * stappen)
        for i in range(max(0, a), min(stappen, b) + 1):
            bezet[i] += 1
    beste, start = None, None
    eind = int(stappen * 0.9)
    for i in range(int(stappen * 0.1), eind + 1):
        if bezet[i] == 0 and start is None:
            start = i
        if (bezet[i] != 0 or i == eind) and start is not None:
            if beste is None or i - start > beste[1] - beste[0]:
                beste = (start, i)
            start = None
    if not beste or (beste[1] - beste[0]) / stappen * breedte < 1.2 * h:
        return None
    grens = x0 + (beste[0] + beste[1]) / 2 / stappen * breedte
    links = [v for v in vakken if v["x1"] <= grens]
    rechts = [v for v in vakken if v["x0"] >= grens]
    if len(links) < 2 or len(rechts) < 2:
        return None
    # Kolommen staan naast elkaar: ze moeten elkaar in de hoogte overlappen
    overlap = min(max(v["y1"] for v in links), max(v["y1"] for v in rechts)) - max(min(v["y0"] for v in links), min(v["y0"] for v in rechts))
    if overlap < 2 * h:
        return None
    return grens


def _kolom_starts(vakken, h):
    """Linkerkanten waar veel regels beginnen (een kolom). Regels die net iets inspringen horen bij dezelfde kolom."""
    xs = sorted(v["x0"] for v in vakken)
    groepen = []
    for x in xs:
        if groepen and x - groepen[-1][-1] <= 2.5 * h:
            groepen[-1].append(x)
        else:
            groepen.append([x])
    return [min(g) for g in groepen if len(g) >= 3]


def _splits_op(v, grens, h):
    """Een regel die de OCR over twee kolommen heen las ("...Gemüsebrühe,Schmand und..."), splitsen waar de
    tweede kolom begint. De tekenplekken van de herkenning zijn grof, dus: het teken dat het dichtst bij het begin
    van de kolom staat, en alleen op een woordgrens. Alleen voor gewone tekst (geen titel). Geeft (links, rechts)."""
    xs = v.get("x_tekens")
    tekst = v["tekst"]
    if not xs or v["h"] > 1.35 * h:
        return None
    plekken = [i for i, c in enumerate(tekst) if not c.isspace()]
    if len(plekken) != len(xs):
        return None
    beste = None
    for k in range(1, len(xs)):
        afstand = abs(xs[k][0] - grens)
        if afstand > 0.8 * h:
            continue
        i, vorig = plekken[k], plekken[k - 1]
        grens_ok = (i - vorig > 1) or tekst[vorig] in ",.;:!?)" or (tekst[i].isupper() and not tekst[vorig].isupper())
        if grens_ok and (beste is None or afstand < beste[0]):
            beste = (afstand, k)
    if beste is None:
        return None
    k = beste[1]
    knip = plekken[k]
    links_t, rechts_t = tekst[:knip].rstrip(), tekst[knip:].lstrip()
    if not links_t or not rechts_t:
        return None

    def deel(t, x_lijst, begin):
        zwak = [(b - begin, e - begin) for b, e in v.get("zwak") or [] if b >= begin and e <= begin + len(t) + 1]
        return {**v, "tekst": t, "x0": x_lijst[0][0], "x1": x_lijst[-1][1], "x_tekens": x_lijst, "zwak": zwak}
    return deel(links_t, xs[:k], 0), deel(rechts_t, xs[k:], knip)


def _kolommen(vakken, diepte):
    """Kolommen op linkerkanten: een titel die over twee kolommen loopt, staat apart (erboven, of ertussen)."""
    h = _mediaan([v["h"] for v in vakken], 20)
    starts = _kolom_starts(vakken, h)
    if len(starts) < 2:
        return None
    kol = [[] for _ in starts]
    breed = []
    te_doen = list(vakken)
    while te_doen:
        v = te_doen.pop(0)
        i = max([j for j, st in enumerate(starts) if st <= v["x0"] + 1.0 * h] or [0])
        volgende = starts[i + 1] if i + 1 < len(starts) else float("inf")
        if v["x1"] > volgende - 0.3 * h:
            stukken = _splits_op(v, volgende, h)
            if stukken:
                links, rechts = stukken
                links["x1"] = min(links["x1"], volgende - 1)  # de tekenplekken zijn grof
                kol[i].append(links)
                te_doen.insert(0, rechts)  # kan nog over een volgende kolom lopen
            else:
                breed.append(v)
        else:
            kol[i].append(v)
    # Grote letters boven alle andere kolommen (de tweede regel van een titel is soms kort): die horen bovenaan
    for j, k in enumerate(kol):
        anderen = [v["y0"] for jj, kk in enumerate(kol) if jj != j for v in kk]
        if not anderen:
            continue
        top = min(anderen)
        kop = [v for v in k if v["h"] >= 1.4 * h and v["y1"] <= top - 0.3 * h]
        if kop:
            breed += kop
            kol[j] = [v for v in k if v not in kop]
    kol = [k for k in kol if k]
    if len(kol) < 2 or any(len(k) < 2 for k in kol):
        return None
    # Kolommen staan naast elkaar: ze overlappen in de hoogte
    for a, b in zip(kol, kol[1:]):
        overlap = min(max(v["y1"] for v in a), max(v["y1"] for v in b)) - max(min(v["y0"] for v in a), min(v["y0"] for v in b))
        if overlap < 2 * h:
            return None
    # Brede regels verdelen de pagina in banden; per band de kolommen van links naar rechts
    breed.sort(key=lambda v: v["y0"])
    grenzen = []
    for v in breed:
        if grenzen and v["y0"] - grenzen[-1][1] < 1.5 * h and not any(grenzen[-1][1] < (x["y0"] + x["y1"]) / 2 < v["y0"] for k in kol for x in k):
            grenzen[-1] = (grenzen[-1][0], max(grenzen[-1][1], v["y1"]), grenzen[-1][2] + [v])
        else:
            grenzen.append((v["y0"], v["y1"], [v]))
    uit = []
    vorige = float("-inf")
    for y0, y1, groep in grenzen + [(float("inf"), float("inf"), [])]:
        for k in kol:
            band = [v for v in k if vorige <= (v["y0"] + v["y1"]) / 2 < y0]
            if band:
                uit += _xy_snede(band, diepte + 1)
        if groep:
            uit.append(groep)
        vorige = y1
    return uit


def _xy_snede(vakken, diepte=0):
    """Pagina in blokken: kolommen naast elkaar worden apart gelezen, links eerst. Een titel of inleiding over de
    hele breedte blijft erboven (of eronder). Gewone tekst in één kolom blijft één blok."""
    if len(vakken) < 4 or diepte > 6:
        return [vakken]
    grens = _goot(vakken)
    if grens is not None:
        links = [v for v in vakken if (v["x0"] + v["x1"]) / 2 < grens]
        rechts = [v for v in vakken if (v["x0"] + v["x1"]) / 2 >= grens]
        return _xy_snede(links, diepte + 1) + _xy_snede(rechts, diepte + 1)
    k = _kolommen(vakken, diepte)
    if k:
        return k
    h = _mediaan([v["h"] for v in vakken], 20)
    op_y = sorted(vakken, key=lambda v: v["y0"])
    # Horizontale sneden op witregels, maar alleen als er daardoor kolommen zichtbaar worden
    onder = op_y[0]["y1"]
    for i in range(1, len(op_y)):
        gat = op_y[i]["y0"] - onder
        if gat >= 0.6 * h:
            boven_deel, onder_deel = op_y[:i], op_y[i:]
            if _goot(boven_deel) is not None or _goot(onder_deel) is not None:
                return _xy_snede(boven_deel, diepte + 1) + _xy_snede(onder_deel, diepte + 1)
        onder = max(onder, op_y[i]["y1"])
    return [vakken]


def _kop_of_voet(r, pagina):
    """Kopregel van het boek of een paginanummer (bovenste of onderste rand, klein)."""
    H = pagina.get("hoogte") or 0
    if not H:
        return False
    t = r["tekst"].strip()
    rand = r["y1"] < 0.07 * H or r["y0"] > 0.93 * H
    if not rand:
        return False
    return bool(re.fullmatch(r"[\d\W]{1,6}", t)) or (_woorden(t) <= 6 and r["h"] <= 1.05 * pagina.get("_tekst_h", r["h"]))


def regels_uit_paginas(paginas):
    """OCR- of PDF-pagina's -> regels in leesvolgorde, elk met: tekst, h, gat (ruimte erboven, in letterhoogtes),
    inspring, breed (deel van de blokbreedte), blok, pagina, zwak_woorden, score."""
    uit = []
    blok_nr = 0
    for pi, p in enumerate(paginas):
        vakken = [dict(r) for r in p.get("regels") or [] if (r.get("tekst") or "").strip()]
        if not vakken:
            continue
        p["_tekst_h"] = _mediaan([v["h"] for v in vakken], 20)
        if not p.get("uitsnede"):  # een kader dat je zelf aanwees, heeft geen kop- of voetregel
            vakken = [v for v in vakken if not _kop_of_voet(v, p)]
        for blok in _xy_snede(vakken):
            regels = _samenvoegen_op_regel(blok)
            if not regels:
                continue
            bx0 = min(r["x0"] for r in regels)
            bx1 = max(r["x1"] for r in regels)
            bb = max(1.0, bx1 - bx0)
            hm = _mediaan([r["h"] for r in regels], 20)
            vorige = None
            for r in regels:
                if vorige is None:
                    gat = 9.0
                elif "yl" in r and "yl" in vorige:
                    gat = ((r["yl"] - r["h"] / 2) - (vorige["yl"] + vorige["h"] / 2)) / hm
                else:
                    gat = (r["y0"] - vorige["y1"]) / hm
                uit.append({"tekst": clean_line(r["tekst"]), "h": r["h"], "rel_h": r["h"] / max(1.0, p["_tekst_h"]),
                            "gat": gat, "inspring": (r["x0"] - bx0) / hm, "breed": (r["x1"] - r["x0"]) / bb,
                            "eind_rechts": (bx1 - r["x1"]) / hm, "blok": blok_nr, "pagina": pi, "y": r["y0"] / max(1.0, p.get("hoogte") or 1),
                            "x0r": r["x0"] / max(1.0, p.get("breedte") or 1), "x1r": r["x1"] / max(1.0, p.get("breedte") or 1),
                            "zwak_woorden": r.get("zwak_woorden", []), "score": r.get("score", 1.0)})
                vorige = r
            blok_nr += 1
    return [r for r in uit if r["tekst"]]


# --------------------------------------------------------------------------- van regels naar een recept

def _titel_kiezen(regels):
    """De titel: de grootste letters bovenaan (foto/PDF), een kopje-stijl (Word), of de eerste gewone regel."""
    met_maat = [r for r in regels if r.get("rel_h")]
    kandidaten = [i for i, r in enumerate(regels[:40]) if not is_kop_ingr(r["tekst"]) and not is_kop_stap(r["tekst"])
                  and not is_meta_regel(r["tekst"]) and len(r["tekst"]) >= 3 and re.search(r"[^\W\d_]{2}", r["tekst"])]
    if not kandidaten:
        return []
    if met_maat:
        eerste_pagina = [i for i in kandidaten if regels[i].get("pagina", 0) == regels[kandidaten[0]].get("pagina", 0)
                         and regels[i].get("y", 0) < 0.45]
        if eerste_pagina:
            grootste = max(regels[i]["rel_h"] for i in eerste_pagina)
            if grootste >= 1.22:
                i0 = next(i for i in eerste_pagina if regels[i]["rel_h"] >= 0.88 * grootste)
                uit = [i0]
                j = i0 + 1
                # Een titel over meer regels: de volgende regel staat er vlak onder en is ook groter dan gewone
                # tekst. (Het vakje van een woord zonder hoge of lage letters, zoals "saus", is lager.)
                while (j < len(regels) and len(uit) < 4 and regels[j].get("blok") == regels[i0].get("blok")
                       and regels[j]["rel_h"] >= max(1.15, 0.5 * grootste) and regels[j]["gat"] < 0.8
                       and not is_meta_regel(regels[j]["tekst"]) and not is_kop_ingr(regels[j]["tekst"])
                       and not lijkt_ingredient(regels[j]["tekst"])):
                    uit.append(j)
                    j += 1
                return uit
    kop = [i for i in kandidaten if regels[i].get("kop") == "titel"] or [i for i in kandidaten if regels[i].get("kop")]
    if kop:
        return [kop[0]]
    eerst = kandidaten[0]
    if lijkt_ingredient(regels[eerst]["tekst"]) and not regels[eerst].get("kop"):
        return []
    return [eerst]


def _ontdubbel_streepje(a, b):
    """Afgebroken woord aan het eind van een regel weer heel maken."""
    if re.search(r"[a-zà-ÿ]-$", a) and re.match(r"^[a-zà-ÿ]", b):
        return a[:-1] + b
    return f"{a} {b}"


def _begint_nieuwe_stap(r, vorige, hm_gat):
    t = r["tekst"]
    if _STAPNUMMER_STRIKT.match(t) or r.get("lijst") == "nummer":
        return True
    if vorige is None:
        return True
    if r.get("alinea"):
        return True
    if r.get("gat", 0) > max(0.75, 1.6 * hm_gat):
        return True
    # wat meer ruimte dan tussen de regels van een alinea, en de vorige regel eindigde een zin of was kort
    if hm_gat + 0.2 < r.get("gat", 0) < 5 and (re.search(r"[.!?)]$", vorige["tekst"]) or vorige.get("eind_rechts", 0) > 2.0):
        return True
    # vorige regel eindigde met een punt en liep niet door tot de rechterkant: einde van een alinea
    if re.search(r"[.!?)]$", vorige["tekst"]) and vorige.get("eind_rechts", 0) > 3.0 and r.get("eind_rechts") is not None:
        return True
    if r.get("inspring", 0) > 1.2 and re.search(r"[.!?]$", vorige["tekst"]):
        return True
    return False


def _gewoon_gat(lijst):
    """De gewone ruimte tussen twee regels in deze lijst (in letterhoogtes)."""
    gaten = [r["gat"] for r in lijst[1:] if r.get("gat") is not None and -2 < r["gat"] < 5]
    return statistics.median(gaten) if gaten else 0.0


# Wat zonder hoeveelheid in elke lijst staat, en dus nooit een kopje is
_ZONDER_HOEVEELHEID = re.compile(
    r"^(?:zout|peper|zout en peper|peper en zout|olie|olijfolie|boter|water|suiker|bloem|salz|pfeffer|salz und pfeffer|"
    r"öl|olivenöl|wasser|zucker|mehl|salt|pepper|salt and pepper|oil|olive oil|sugar|flour|sel|poivre|sel et poivre|"
    r"huile|huile d'olive|eau|sucre|farine)\b", re.I)


def _lijkt_kopje(t, r, volgende, gewoon):
    """Een kopje zonder dubbele punt in een ingrediëntenlijst ("Yoghurtmayonaise", "Voor de saus"): kort, met een
    hoofdletter, geen hoeveelheid en geen opsommingsteken, er volgt een ingrediënt, en er staat duidelijk meer ruimte
    boven dan tussen de ingrediënten (of het is de eerste regel van een kader dat je zelf aanwees)."""
    if _OPSOMMING.match(r["tekst"]) or r.get("lijst") == "opsomming":
        return False
    if _HOEVEEL.match(t) or lijkt_ingredient(t) or not re.match(r"^[A-ZÀ-Ý]", t) or _ZONDER_HOEVEELHEID.match(t):
        return False
    if _woorden(t) > 4 or len(t) > 40 or re.search(r"[.,;!?]$", t):
        return False
    if volgende is None or not lijkt_ingredient(_OPSOMMING.sub("", volgende["tekst"]).strip()):
        return False
    gat = r.get("gat")
    ruimer = gat is not None and gewoon + 0.2 <= gat < 5
    return ruimer or bool(r.get("_eerste_van_kader"))


def _ingredienten(lijst):
    """Ingrediëntregels (in volgorde) -> (groepen, losse zinnen).

    Een regel met "_los" begint los van de vorige (er stond iets anders tussen). Groepen: [{"name", "items",
    "_zwak"}]. Losse zinnen: een zin ver onder de lijst (een onderschrift of inleiding) is geen ingrediënt."""
    groepen = [{"name": "", "items": [], "_zwak": []}]
    los_zinnen = []
    gewoon = _gewoon_gat(lijst)
    vorige = None
    item_inspring = 0.0
    for n, r in enumerate(lijst):
        if r.get("_los"):
            vorige = None
        t = _OPSOMMING.sub("", r["tekst"]).strip()
        zwak = r.get("zwak_woorden", [])
        if r.get("gat", 0) >= 2.5 and not _HOEVEEL.match(t) and _ZIN.search(t) and _woorden(t) >= 5:
            los_zinnen.append(r)
            vorige = None
            continue
        volgende = lijst[n + 1] if n + 1 < len(lijst) and not lijst[n + 1].get("_los") else None
        groepkop = (t.endswith(":") and len(t) < 60 and not _HOEVEEL.match(t)) or (
            t.upper() == t and re.search(r"[^\W\d_]{3}", t) and len(t) < 40 and not _HOEVEEL.match(t)
            and not lijkt_ingredient(t)) or _lijkt_kopje(t, r, volgende, gewoon)
        if groepkop:
            groepen.append({"name": t.rstrip(":：").strip().capitalize() if t.isupper() else t.rstrip(":：").strip(),
                            "items": [], "_zwak": []})
            vorige = None
            continue
        # Een ingrediënt dat op de volgende regel doorloopt: er staat nog een haakje open, de vorige regel eindigt
        # midden in iets ("of", een komma), of deze regel springt in ten opzichte van het begin van het ingrediënt
        # (hangende inspringing). Zonder plek (Word, tekst) is elke alinea een eigen ingrediënt.
        vt = vorige["tekst"] if vorige else ""
        haakje_open = vt.count("(") > vt.count(")")
        open_eind = bool(re.search(r"[,(\-–/]$|\b(?:en|of|and|or|met|with|und|oder|et|ou)$", vt))
        if vorige is None or r.get("lijst") == "opsomming" or r.get("gat", 0) >= 0.9:
            doorloop = False
        elif r.get("alinea") or vorige.get("eind_rechts") is None:
            doorloop = (haakje_open or open_eind) and bool(re.match(r"^[a-zà-ÿ(]", t)) and not r.get("alinea")
        else:
            inspring = r.get("inspring", 0) - item_inspring >= 0.2
            doorloop = haakje_open or (open_eind and not lijkt_ingredient(t)) or (inspring and not _HOEVEEL.match(t))
        groep = groepen[-1]
        if doorloop and groep["items"]:
            groep["items"][-1] = _ontdubbel_streepje(groep["items"][-1], t)
            groep["_zwak"][-1] += zwak
        else:
            groep["items"].append(t)
            groep["_zwak"].append(list(zwak))
            item_inspring = r.get("inspring", 0)
        vorige = {**r, "tekst": t}
    return [g for g in groepen if g["items"]], los_zinnen


def _stappen(lijst):
    """Stapregels (in volgorde) -> groepen [{"name", "steps", "_zwak"}]. Alinea's worden stappen (genummerd,
    witregel, inspringing), met afgebroken woorden heel. Een regel met "_los" begint een nieuwe stap."""
    groepen = [{"name": "", "steps": [], "_zwak": []}]
    gaten = [r.get("gat", 0) for r in lijst if r.get("gat", 9) < 5]
    hm_gat = _mediaan(gaten, 0.4) if gaten else 0.4
    vorige = None
    los_nummer = False
    for r in lijst:
        if r.get("_los"):
            vorige = None
        t = _OPSOMMING.sub("", r["tekst"].strip())
        if t.endswith(":") and len(t) < 50 and not _STAPNUMMER.match(t):
            groepen.append({"name": t.rstrip(":").strip(), "steps": [], "_zwak": []})
            vorige = None
            continue
        groep = groepen[-1]
        # Een los stapnummer op een eigen regel (grote cijfers in de kantlijn): de volgende regel begint een stap
        if re.fullmatch(r"(?:stap|step|schritt|étape)?\s*\d{1,2}[.)]?", t, re.I):
            los_nummer = True
            continue
        # "1 Verwarm de oven": een nummer zonder punt telt als stapnummer als het het volgende nummer is
        verwacht = sum(len(g["steps"]) for g in groepen) + 1
        m = _STAPNUMMER.match(t)
        nummer = bool(_STAPNUMMER_STRIKT.match(t)) or (m and int(m.group(1)) == verwacht and re.match(r"\d{1,2}\s*[.):\-–]?\s+[*\"„“(]*[A-ZÀ-Ý\d]", t.lstrip()))
        nieuw = los_nummer or nummer or _begint_nieuwe_stap(r, vorige, hm_gat) or not groep["steps"]
        los_nummer = False
        schoon = _STAPNUMMER.sub("", t, count=1) if (nummer or r.get("lijst") == "nummer") else t
        if nieuw:
            groep["steps"].append(schoon)
            groep["_zwak"].append(list(r.get("zwak_woorden", [])))
        else:
            groep["steps"][-1] = _ontdubbel_streepje(groep["steps"][-1], schoon)
            groep["_zwak"][-1] += r.get("zwak_woorden", [])
        vorige = r
    return [g for g in groepen if g["steps"]]


def maak_recept(regels, *, standaard_titel=""):
    """Regels (in leesvolgorde) -> (recept, onzeker). onzeker: [{"waar": "titel"|"ingr"|"stap", "groep", "index", "woorden"}]"""
    regels = [r for r in regels if r.get("tekst") and not re.fullmatch(r"[^A-Za-zÀ-ÿ0-9]{1,3}", r["tekst"].strip())]
    if not regels:
        return None, []
    r_meta = {"servings": None, "prep_min": None, "cook_min": None, "total_min": None}
    gebruikt = set()

    # Titel
    titel_i = _titel_kiezen(regels)
    titel = " ".join(regels[i]["tekst"] for i in titel_i).strip()
    titel_zwak = [w for i in titel_i for w in regels[i].get("zwak_woorden", [])]
    gebruikt.update(titel_i)

    # Porties en tijden (losse regels, of in een regel met meer)
    for i, r in enumerate(regels):
        if i in gebruikt:
            continue
        t = r["tekst"]
        if is_meta_regel(t) or (len(t) < 80 and (porties_uit(t) or tijden_uit(t)) and not lijkt_ingredient(t) and not lijkt_stap(t)):
            n = porties_uit(t)
            if n and not r_meta["servings"]:
                r_meta["servings"] = n
            for k, v in tijden_uit(t).items():
                r_meta[k] = r_meta[k] or v
            if is_meta_regel(t):
                gebruikt.add(i)

    # Secties: kopjes geven de doorslag; zonder kopjes beslist de inhoud per blok.
    sectie = [None] * len(regels)
    huidig = None
    for i, r in enumerate(regels):
        t = r["tekst"]
        if i in gebruikt:
            continue
        if is_kop_ingr(t):
            huidig = "ingr"
            sectie[i] = "kop_ingr"
            continue
        if is_kop_stap(t):
            huidig = "stap"
            sectie[i] = "kop_stap"
            continue
        if is_kop_notitie(t):
            huidig = "notitie"
            sectie[i] = "kop_notitie"
            continue
        if OTHER_RE.match(t) and len(t) < 40 and t.rstrip().endswith(":"):
            huidig = "notitie"
            sectie[i] = "kop_notitie"
            continue
        sectie[i] = huidig
    heeft_koppen = any(s in ("kop_ingr", "kop_stap") for s in sectie)

    # Per blok (of zonder geometrie: per stuk tussen kopjes) de inhoud wegen
    blokken = {}
    for i, r in enumerate(regels):
        if i in gebruikt or (sectie[i] or "").startswith("kop"):
            continue
        blokken.setdefault((r.get("blok", 0), sectie[i]), []).append(i)
    for (blok, s), idx in blokken.items():
        if s is not None:
            continue
        ingr = sum(1 for i in idx if lijkt_ingredient(regels[i]["tekst"]) or regels[i].get("lijst") == "opsomming")
        stap = sum(1 for i in idx if lijkt_stap(regels[i]["tekst"]) or regels[i].get("lijst") == "nummer")
        kort = sum(1 for i in idx if _woorden(regels[i]["tekst"]) <= 6 and not re.search(r"[.!?]$", regels[i]["tekst"]))
        if ingr >= max(1, 0.4 * len(idx)) or (ingr >= 1 and kort >= 0.7 * len(idx) and stap <= 0.2 * len(idx)):
            soort = "ingr"
        elif stap >= max(1, 0.5 * len(idx)):
            soort = "stap"
        else:
            soort = "intro"
        if not heeft_koppen and soort == "intro" and len(idx) <= 3 and all(_woorden(regels[i]["tekst"]) <= 6 for i in idx):
            soort = "ingr" if ingr else "intro"
        for i in idx:
            sectie[i] = soort
    # Een losse zin onderaan de bladzijde, niet onder de bereiding (een onderschrift bij het recept): omschrijving
    stap_blokken = {}
    for (blok, s_), idx in blokken.items():
        if s_ is None and idx and sectie[idx[0]] == "stap":
            stap_blokken[blok] = idx
    if len(stap_blokken) > 1:
        hoofd = max(stap_blokken.values(), key=len)
        h0, h1 = min(regels[i].get("x0r", 0) for i in hoofd), max(regels[i].get("x1r", 1) for i in hoofd)
        for idx in stap_blokken.values():
            if idx is hoofd or len(idx) > 2 or not all("x0r" in regels[i] for i in idx):
                continue
            x0, x1 = min(regels[i]["x0r"] for i in idx), max(regels[i]["x1r"] for i in idx)
            overlap = max(0.0, min(x1, h1) - max(x0, h0)) / max(1e-6, x1 - x0)
            if overlap < 0.3 and all(regels[i].get("y", 0) >= 0.8 and re.search(r"[.!?]$", regels[i]["tekst"]) for i in idx):
                for i in idx:
                    sectie[i] = "onderschrift"
    # Zonder kopjes en zonder geometrie (platte tekst): regel voor regel
    for i, r in enumerate(regels):
        if sectie[i] in (None,) and i not in gebruikt:
            sectie[i] = "ingr" if lijkt_ingredient(r["tekst"]) else ("stap" if lijkt_stap(r["tekst"]) else "intro")
    # Inleiding ná de ingrediënten met zinnen is eigenlijk bereiding
    eerste_ingr = next((i for i, s in enumerate(sectie) if s == "ingr"), None)
    for i, s in enumerate(sectie):
        if s == "intro" and eerste_ingr is not None and i > eerste_ingr and lijkt_stap(regels[i]["tekst"]):
            sectie[i] = "stap"

    # Ingrediënten: regels, doorlopende regels aan de vorige plakken, kopjes ("Voor de saus") als groep
    lijst, los = [], False
    for i, r in enumerate(regels):
        if sectie[i] != "ingr" or i in gebruikt:
            if sectie[i] in ("kop_stap", "stap"):
                los = True
            continue
        lijst.append({**r, "_los": los})
        los = False
    ingr_groepen, los_zinnen = _ingredienten(lijst)

    # Stappen: alinea's (genummerd, witregel, inspringing), met afgebroken woorden heel
    lijst, los = [], False
    for i, r in enumerate(regels):
        if sectie[i] != "stap" or i in gebruikt:
            if sectie[i] not in (None, "stap"):
                los = True
            continue
        lijst.append({**r, "_los": los})
        los = False
    stap_groepen = _stappen(lijst)

    # Inleiding (beschrijving) en notities
    intro = " ".join([regels[i]["tekst"] for i in range(len(regels)) if sectie[i] in ("intro", "onderschrift") and i not in gebruikt]
                     + [r["tekst"] for r in los_zinnen])
    notities = "\n".join(regels[i]["tekst"] for i in range(len(regels)) if sectie[i] == "notitie" and i not in gebruikt)

    if not titel:
        titel = standaard_titel or (ingr_groepen[0]["items"][0] if not stap_groepen and ingr_groepen else "")
    recept = {
        "title": titel[:200] or standaard_titel or "Recept",
        "description": clean(re.sub(r"-\s+(?=[a-zà-ÿ])", "", intro))[:1200],
        "image": "",
        "ingredient_groups": [{"name": g["name"], "items": [clean_line(x) for x in g["items"]]} for g in ingr_groepen],
        "instruction_groups": [{"name": g["name"], "steps": [clean(x) for x in g["steps"]]} for g in stap_groepen],
        "notes": clean(notities)[:4000],
        "method": "bestand",
        **{k: v for k, v in r_meta.items() if v},
    }
    recept = finalize(recept, "", {})
    onzeker = []
    if titel_zwak:
        onzeker.append({"waar": "titel", "groep": 0, "index": 0, "woorden": titel_zwak[:6]})
    for gi, g in enumerate(ingr_groepen):
        for ii, w in enumerate(g["_zwak"]):
            if w:
                onzeker.append({"waar": "ingr", "groep": gi, "index": ii, "woorden": w[:6]})
    for gi, g in enumerate(stap_groepen):
        for si, w in enumerate(g["_zwak"]):
            if w:
                onzeker.append({"waar": "stap", "groep": gi, "index": si, "woorden": w[:6]})
    return (recept if is_usable(recept) else None), onzeker


# --------------------------------------------------------------------------- zelf aangewezen kaders

ROLLEN = ("titel", "ingredienten", "bereiding", "porties", "bereidingstijd", "kooktijd", "omschrijving", "tip")

_DUUR = re.compile(
    r"(?:(?P<klok>\d{1,2}):(?P<klokmin>\d{2}))|"
    r"(?P<getal>\d{1,3}(?:[.,]\d)?\s?[½¼¾]?|[½¼¾])\s*(?P<eenheid>uur|uren|u\b|hours?|hrs?|h\b|std|stunden?|heures?|"
    r"min(?:uten|utes|uut|\.)?|m[il1][mn]u?t?\w{0,3})(?:\s*(?:en|and|und|et)?\s*(?P<extra>\d{1,2})\s*m\w*)?",
    re.I)


def duur_uit(t):
    """De eerste tijdsduur in een tekst, in minuten: "15 minuten", "1½ uur", "1,5 uur", "1 uur 30 min", "1:30"."""
    m = _DUUR.search(t or "")
    if not m:
        return None
    if m.group("klok"):
        return int(m.group("klok")) * 60 + int(m.group("klokmin"))
    g = m.group("getal").replace(",", ".").replace(" ", "")
    breuk = {"½": 0.5, "¼": 0.25, "¾": 0.75}
    n = (float(g[:-1] or 0) + breuk[g[-1]]) if g[-1] in breuk else float(g)
    if re.match(r"(?:u|h|std|stu|heu)", m.group("eenheid"), re.I):
        n *= 60
    n = round(n) + int(m.group("extra") or 0)
    return n if 0 < n <= 60 * 24 * 14 else None


def _achter_elkaar(kaders, rol):
    """De regels van alle kaders met deze rol, in de volgorde waarin je ze tekende. Het eerste van elk volgend
    kader begint los (een nieuw ingrediënt of een nieuwe stap), behalve een zin die in het volgende kader verder
    loopt (bereiding over twee kolommen)."""
    uit = []
    for regels in kaders.get(rol, []):
        for j, r in enumerate(regels):
            los = j == 0 and bool(uit)
            if los and rol == "bereiding" and not re.search(r"[.!?:]$", uit[-1]["tekst"]) and re.match(r"^[a-zà-ÿ]", r["tekst"]):
                los = False
                r = {**r, "gat": 0.0}
            uit.append({**r, "_los": los, "_eerste_van_kader": j == 0})
    return uit


def maak_delen(kaders):
    """Kaders die je zelf op een foto aanwees -> (deel, onzeker, delen).

    kaders: [(rol, regels)] in de volgorde waarin ze getekend zijn; regels zoals regels_uit_paginas ze geeft.
    deel bevat alleen wat de aangewezen kaders opleveren (titel, ingrediënten, stappen, porties, tijden,
    omschrijving, tip); delen zegt welke rollen iets opleverden. De rest van het recept blijft zoals het was."""
    per = {}
    for rol, regels in kaders:
        if rol in ROLLEN:
            per.setdefault(rol, []).append([r for r in regels if r.get("tekst") and not re.fullmatch(r"[^A-Za-zÀ-ÿ0-9]{1,3}", r["tekst"].strip())])
    deel, onzeker, delen = {}, [], []

    def tekst_van(rol, scheiding=" "):
        stukken = [" ".join(r["tekst"] for r in regels) for regels in per.get(rol, []) if regels]
        return re.sub(r"(?<=[a-zà-ÿ])-\s+(?=[a-zà-ÿ])", "", scheiding.join(stukken)).strip()

    if per.get("titel"):
        titel = tekst_van("titel")
        if titel:
            deel["title"] = clean_line(titel)[:200]
            delen.append("titel")
            zwak = [w for regels in per["titel"] for r in regels for w in r.get("zwak_woorden", [])]
            if zwak:
                onzeker.append({"waar": "titel", "groep": 0, "index": 0, "woorden": zwak[:6]})
    if per.get("ingredienten"):
        groepen, los_zinnen = _ingredienten(_achter_elkaar(per, "ingredienten"))
        if groepen:
            deel["ingredient_groups"] = [{"name": g["name"], "items": [getal_los(clean_line(x)) for x in g["items"]]} for g in groepen]
            delen.append("ingredienten")
            for gi, g in enumerate(groepen):
                for ii, w in enumerate(g["_zwak"]):
                    if w:
                        onzeker.append({"waar": "ingr", "groep": gi, "index": ii, "woorden": w[:6]})
        if los_zinnen and not per.get("omschrijving"):
            deel["description"] = clean(" ".join(r["tekst"] for r in los_zinnen))[:1200]
            delen.append("omschrijving")
    if per.get("bereiding"):
        groepen = _stappen(_achter_elkaar(per, "bereiding"))
        if groepen:
            deel["instruction_groups"] = [{"name": g["name"], "steps": [clean(x) for x in g["steps"]]} for g in groepen]
            delen.append("bereiding")
            for gi, g in enumerate(groepen):
                for si, w in enumerate(g["_zwak"]):
                    if w:
                        onzeker.append({"waar": "stap", "groep": gi, "index": si, "woorden": w[:6]})
    # Porties en tijden: woorden in het kader ("Kooktijd: 5 min") geven de doorslag; staat er alleen een getal of
    # een tijd, dan is het wat het kader zegt dat het is.
    for rol in ("porties", "bereidingstijd", "kooktijd"):
        if not per.get(rol):
            continue
        tekst = tekst_van(rol)
        n = porties_uit(tekst)
        tijden = tijden_uit(tekst)
        if n:
            deel["servings"] = n
        for k, v in tijden.items():
            if k != "total_min" or rol == "porties":
                deel.setdefault(k, v)
        if rol == "porties" and not n:
            m = re.search(r"\b(\d{1,3})\b", _DUUR.sub(" ", _TIJD.sub(" ", tekst)))  # geen getal van een tijd
            if m and 1 <= int(m.group(1)) <= 200:
                deel["servings"] = int(m.group(1))
        elif rol == "bereidingstijd":
            v = tijden.get("prep_min") or tijden.get("total_min") or duur_uit(tekst)
            if v:
                deel["prep_min"] = v
        elif rol == "kooktijd":
            v = tijden.get("cook_min") or tijden.get("total_min") or duur_uit(tekst)
            if v:
                deel["cook_min"] = v
    for rol, veld in (("porties", "servings"), ("bereidingstijd", "prep_min"), ("kooktijd", "cook_min")):
        if per.get(rol) and deel.get(veld):
            delen.append(rol)
    if per.get("omschrijving"):
        tekst = tekst_van("omschrijving")
        if tekst:
            deel["description"] = clean(tekst)[:1200]
            delen.append("omschrijving")
    if per.get("tip"):
        tekst = tekst_van("tip", "\n")
        if tekst:
            deel["notes"] = clean(tekst)[:4000]
            delen.append("tip")
    return deel, onzeker, delen
