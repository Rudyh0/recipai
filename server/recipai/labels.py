"""Labels voor het zoeken in je eigen receptenboek: soort gerecht (pasta, pizza, soep, ...), keuken (Italiaans,
Grieks, Spaans, ...), gang (voorgerecht, hoofdgerecht, nagerecht, ...) en de tijd in minuten.

Eerst wat de site zelf meegeeft (recipeCategory, recipeCuisine, keywords), dan woorden in de titel, dan kenmerkende
ingrediënten. Nederlands en Engels (en de gangbare namen van gerechten in andere talen). Je kunt de labels zelf
aanpassen in de editor; dan rekent RecipAI ze niet opnieuw uit.
"""
import hashlib
import re
import unicodedata

# --------------------------------------------------------------------------- soort gerecht
# naam -> (woorden in de titel of in keywords/categorie)
SOORTEN = {
    "pasta": r"pasta|spaghetti|penne|tagliatelle|fettuccine|linguine|lasagne|lasagna|macaroni|ravioli|tortellini|rigatoni|"
             r"fusilli|farfalle|orecchiette|pappardelle|bucatini|cannelloni|orzo|gnocchi|carbonara|bolognese|cacio e pepe|"
             r"amatriciana|puttanesca|arrabbiata|aglio e olio|alfredo|mac and cheese|mac ?& ?cheese|pastitsio",
    "pizza": r"pizza|calzone|flammkuchen|pinsa",
    "soep": r"\w*soep\w*|soup|bisque|chowder|gazpacho|minestrone|bouillon|velout[eé]|potage|ramen|pho|harira|borscht|suppe|zuppa|sopa",
    "salade": r"\w*salade\w*|salad|slaatje|coleslaw|tabouleh|tabbouleh|fattoush|insalata|ensalada|salat",
    "curry": r"curry|korma|tikka|masala|vindaloo|rendang|dal|dhal|daal",
    "stoofpot": r"stoof\w*|\w*stoof|stew|stoofpot|stoofvlees|ragout|ragu|goulash|goulasch|chili con carne|chili sin carne|tajine|tagine|"
                r"bourguignon|cassoulet|hachee|stifado",
    "ovenschotel": r"\w*ovenschotel\w*|\w*schotel|casserole|gratin|bake|traybake|moussaka|pastitsio|enchiladas|shepherd'?s pie|"
                   r"cottage pie|lasagne|lasagna",
    "risotto": r"risotto",
    "rijst": r"rijst|rice|paella|nasi|biryani|pilav|pilaf|jambalaya|risotto|fried rice|bibimbap|poke",
    "noedels": r"noedels|noodles|noodle|mie|bami|pad thai|ramen|udon|soba|lo mein|chow mein|japchae",
    "wok": r"wok|roerbak|stir[- ]?fry|stir[- ]?fried",
    "burger": r"burger|burgers|hamburger",
    "taco's en wraps": r"taco|tacos|taquitos|flautas|tostadas|wrap|wraps|burrito|quesadilla|fajita|fajitas|enchilada|tortilla wrap",
    "sandwich": r"sandwich|tosti|panini|broodje|toastie|bagel|croque",
    "hartige taart": r"quiche|hartige taart|tarte salée|galette|pie with|pot pie|börek|borek|spanakopita",
    "gebak": r"\w*cakes?(?<!pancake)(?<!pancakes)(?<!fishcake)(?<!fishcakes)(?<!crabcake)(?<!crabcakes)(?<!hotcakes)"
             r"(?<!crab cake)(?<!crab cakes)(?<!fish cake)(?<!fish cakes)(?<!rice cake)(?<!rice cakes)|"
             r"\w*koek(?:en|je|jes)?(?<!pannenkoek)(?<!pannenkoeken)(?<!pannenkoekje)(?<!pannenkoekjes)|\w*taart\w*|tart|cheesecake|brownie|brownies|muffin|muffins|cupcake|cupcakes|cookie|cookies|koekjes|koekje|"
             r"biscuits|scones|donut|donuts|doughnut|doughnuts|gebak|bundt|crumble|cobbler|pie|tarte|kuchen|torte|"
             r"baklava|cannoli|pizzelles|gingerbread|peperkoek|ontbijtkoek|cinnamon rolls?|kaneelbroodjes",
    "brood": r"\w*brood|bread|focaccia|naan|pita|ciabatta|baguette|bolletjes|broodjes|brioche|challah|rolls|flatbread|"
             r"sourdough|zuurdesem",
    "dessert": r"dessert|toetje|nagerecht|ijs|ice cream|sorbet|mousse|pudding|panna cotta|crème brûlée|creme brulee|"
               r"tiramisu|trifle|parfait|semifreddo|vla|bavarois|flan",
    "ontbijt": r"ontbijt|breakfast|pannenkoek|pannenkoeken|pancake|pancakes|wentelteefjes|french toast|granola|muesli|"
               r"oatmeal|havermout|porridge|overnight oats|omelet|omelette|shakshuka|eggs benedict|smoothie bowl",
    "saus en dip": r"\w*saus|sauce|dip|dressing|pesto|hummus|houmous|tzatziki|guacamole|salsa|aioli|mayonaise|chimichurri|"
                   r"marinade|vinaigrette|gravy|jus",
    "drankje": r"smoothie|cocktail|mocktail|limonade|lemonade|milkshake|ijsthee|iced tea|thee|tea|koffie|coffee|sangria|punch",
    "snack": r"snack|hapje|hapjes|borrelhap|bitterballen|kroketten|nachos|chips|crackers|popcorn|energy balls|"
             r"spring rolls|loempia|samosa|empanadas|tapas|bruschetta|crostini",
}

# --------------------------------------------------------------------------- keuken
# naam -> (woorden voor de keuken zelf, kenmerkende gerechten/ingrediënten)
KEUKENS = {
    "Italiaans": (r"itali\w*|italian",
                  r"pasta|spaghetti|penne|tagliatelle|lasagne|lasagna|risotto|pizza|pesto|parmezaan|parmesan|parmigiano|"
                  r"pecorino|mozzarella|burrata|prosciutto|pancetta|carbonara|bolognese|tiramisu|panna cotta|focaccia|"
                  r"bruschetta|gnocchi|osso buco|saltimbocca|caprese|minestrone|arancini|ricotta|mascarpone|cannoli|"
                  r"porcini|funghi|al forno|aglio|cacio"),
    "Spaans": (r"spaan?s\w*|spanish|espa[ñn]ol\w*",
               r"paella|chorizo|tapas|gazpacho|patatas bravas|tortilla de patatas|tortilla española|manchego|jamón|"
               r"serrano|churros|albóndigas|albondigas|sangria|pimentón|crema catalana|salmorejo|croquetas"),
    "Grieks": (r"griek\w*|greek|greece",
               r"tzatziki|souvlaki|gyros|moussaka|spanakopita|feta|halloumi|kleftiko|pastitsio|soutzoukakia|dolmades|"
               r"keftedes|horiatiki|stifado|avgolemono|baklava|kalamata"),
    "Frans": (r"frans\w*|french|fran[çc]ais\w*",
              r"bourguignon|ratatouille|quiche|crêpe|crepe|croissant|coq au vin|bouillabaisse|cassoulet|soufflé|souffle|"
              r"crème brûlée|creme brulee|tarte tatin|gratin dauphinois|niçoise|nicoise|béarnaise|bearnaise|clafoutis|"
              r"madeleines|confit|tarte fine|croque"),
    "Mexicaans": (r"mexica\w*|mexican",
                  r"taco|tacos|taquitos|burrito|enchilada|quesadilla|guacamole|fajita|nachos|salsa verde|mole|chipotle|jalapeño|"
                  r"jalapeno|pozole|tamales|elote|churros"),
    "Indiaas": (r"indiaa?s\w*|indian",
                r"garam masala|tikka|tandoori|korma|vindaloo|biryani|dal|dhal|daal|naan|paneer|chana|samosa|chutney|"
                r"raita|pakora|masala|ghee|tadka|saag|aloo"),
    "Thais": (r"thai\w*|thais",
              r"pad thai|tom yum|tom kha|green curry|groene curry|red curry|rode curry|massaman|larb|som tam|"
              r"citroengras|lemongrass|vissaus|fish sauce|galangal|kaffir"),
    "Chinees": (r"chine\w*|chinese",
                r"dim sum|dumplings|kung pao|mapo|char siu|chow mein|lo mein|wonton|bao|hoisin|sichuan|szechuan|"
                r"five spice|vijfkruiden|peking|sweet and sour|zoetzuur|bok choy|paksoi"),
    "Japans": (r"japan\w*|japanese",
               r"sushi|sashimi|ramen|udon|soba|miso|teriyaki|tempura|katsu|yakitori|gyoza|onigiri|matcha|dashi|"
               r"mirin|okonomiyaki|donburi|furikake|wasabi|nori"),
    "Koreaans": (r"korea\w*|korean", r"kimchi|bibimbap|bulgogi|gochujang|japchae|tteokbokki|korean fried chicken"),
    "Vietnamees": (r"vietnam\w*", r"pho|banh mi|bánh mì|spring rolls|summer rolls|nuoc cham|bún|bun cha"),
    "Indonesisch": (r"indonesi\w*", r"nasi goreng|bami goreng|sate|saté|satay|rendang|gado gado|sambal|ketjap|kecap|"
                                     r"seroendeng|atjar|babi pangang|gado-gado|serundeng"),
    "Marokkaans": (r"marok\w*|moroccan", r"tajine|tagine|couscous|ras el hanout|harira|merguez|chermoula|pastilla|zaalouk"),
    "Turks": (r"turk\w*|turkish", r"börek|borek|köfte|kofte|kebab|kebap|lahmacun|pide|baklava|menemen|ayran|sumak|sumac"),
    "Mediterraans": (r"mediterra\w*", r"(?!x)x"),
    "Midden-Oosters": (r"midden-?oost\w*|middle eastern|libanee?s\w*|lebanese|israel\w*|perzisch|persian|arabe|arabic|arabisch\w*|syri\w*",
                       r"hummus|houmous|falafel|shawarma|tabouleh|tabbouleh|fattoush|za'?atar|tahini|tahin|"
                       r"baba ganoush|shakshuka|labneh|freekeh|sumac|halloumi"),
    "Amerikaans": (r"amerika\w*|american|southern|tex-?mex",
                   r"burger|mac and cheese|mac ?& ?cheese|bbq|barbecue|pulled pork|cornbread|brownies|pancakes|"
                   r"cheesecake|buttermilk|chocolate chip|coleslaw|meatloaf|cobbler|biscuits and gravy"),
    "Nederlands": (r"nederland\w*|hollands\w*|dutch|oudhollands\w*",
                   r"stamppot|hutspot|erwtensoep|snert|poffertjes|bitterballen|kroketten|hachee|zuurkool|boerenkool|"
                   r"draadjesvlees|speculaas|oliebollen|appeltaart|stroopwafel|kapucijners|slavinken|jachtschotel"),
    "Duits": (r"duits\w*|german|deutsch\w*",
              r"schnitzel|sauerkraut|bratwurst|spätzle|spaetzle|kartoffelsalat|rouladen|rinderrouladen|strudel|"
              r"kuchen|sauerbraten|currywurst|knödel|pretzel|brezel"),
    "Brits": (r"brit\w*|engels\w*|english|scottish",
              r"shepherd'?s pie|cottage pie|fish and chips|scones|yorkshire pudding|sunday roast|crumble|trifle|"
              r"bangers|toad in the hole|sticky toffee"),
}

# --------------------------------------------------------------------------- gang
GANGEN = ["voorgerecht", "soep", "hoofdgerecht", "bijgerecht", "nagerecht", "ontbijt", "lunch", "snack", "drankje"]
GANG_WOORDEN = {
    "voorgerecht": r"voorgerecht|appetizer|appetiser|starter|entrée|entree|antipasti|antipasto|amuse|tapas|hors d'?oeuvre|"
                   r"vorspeise|primo",
    "soep": r"\w*soep\w*|soup|suppe|zuppa",
    "hoofdgerecht": r"hoofdgerecht|main course|main dish|mains|main|dinner|diner|avondeten|plat principal|hauptgericht|"
                    r"secondo|entrée principale|plat",
    "bijgerecht": r"bijgerecht|side dish|sides|side|accompaniment|beilage|contorno",
    "nagerecht": r"nagerecht|dessert|desserts|toetje|sweet|zoet|nachspeise|dolce|dolci|postre|postres",
    "ontbijt": r"ontbijt|breakfast|brunch|frühstück",
    "lunch": r"lunch",
    "snack": r"snack|snacks|hapje|borrel|tussendoortje|party food|finger food",
    "drankje": r"drankje|drink|drinks|beverage|cocktail|smoothie|getränk",
}
# soort -> gang als er niets anders bekend is
SOORT_GANG = {
    "pasta": "hoofdgerecht", "pizza": "hoofdgerecht", "soep": "soep", "salade": "bijgerecht", "curry": "hoofdgerecht",
    "stoofpot": "hoofdgerecht", "ovenschotel": "hoofdgerecht", "risotto": "hoofdgerecht", "rijst": "hoofdgerecht",
    "noedels": "hoofdgerecht", "wok": "hoofdgerecht", "burger": "hoofdgerecht", "taco's en wraps": "hoofdgerecht",
    "sandwich": "lunch", "hartige taart": "hoofdgerecht", "gebak": "nagerecht", "dessert": "nagerecht",
    "ontbijt": "ontbijt", "drankje": "drankje", "snack": "snack", "brood": "bijgerecht", "saus en dip": "bijgerecht",
}

VLEES = r"kip|kippen\w*|kipfilet\w*|kipdij\w*|chicken|rund\w*|beef|varken\w*|pork|lam|lams\w*|lamb|\w*gehakt\w*|" \
        r"\w*worst\w*|\w*vlees|\w*lappen|guanciale|lardons?|lardo|mortadella|n?'?nduja|coppa|bresaola|shoarma|döner|" \
        r"gyros|souvlaki|spareribs|ribs|kotelet\w*|karbonade\w*|sukade|entrecote|ossenhaas|varkenshaas|drumsticks|" \
        r"ground (?:beef|pork|lamb|turkey)|spek\w*|bacon|ham|worst\w*|sausages?|chorizo|salami|prosciutto|pancetta|" \
        r"kalkoen\w*|turkey|eend\w*|duck|biefstuk|steak|vlees|meat|veal|kalf\w*|ossenstaart|lever|rouladen|schnitzel|" \
        r"gehaktballen|meatballs|merguez|pulled pork|gelatine|frango|pollo|poulet|huhn|hähnchen|haehnchen|carne|viande|" \
        r"fleisch|rind|rinder\w*|schwein\w*|porc|boeuf|bœuf|agneau|cerdo|ternera|maiale|manzo|agnello|speck|jamon|jamón"
VIS = r"vis|fish|pesce|poisson|fisch|pescado|saumon|lachs|salmone|zalm|salmon|tonijn|tuna|kabeljauw|cod|garnalen|garnaal|shrimp|prawn|prawns|mosselen|mussels|inktvis|" \
      r"squid|ansjovis|anchov\w*|makreel|mackerel|forel|trout|scampi|kreeft|lobster|krab|crab|sardine\w*|zeebaars|" \
      r"sea bass|heilbot|halibut|schol|tilapia|pangasius|haring|herring|oesters|oysters|sint-jakobsschelpen|scallops|vissaus|fish sauce"


def _norm(t):
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _woord(patroon):
    return re.compile(r"(?<![a-z])(?:" + _norm(patroon) + r")(?![a-z])")


_SOORT_RE = {k: _woord(v) for k, v in SOORTEN.items()}
_KEUKEN_NAAM = {k: _woord(v[0]) for k, v in KEUKENS.items()}
_KEUKEN_TEKEN = {k: _woord(v[1]) for k, v in KEUKENS.items()}
_GANG_RE = {k: _woord(v) for k, v in GANG_WOORDEN.items()}
_VLEES = _woord(VLEES)
_VIS = _woord(VIS)
_ZONDER = re.compile(r"\b(?:vegetari\w*|vegan\w*|plantaardig\w*|zonder vlees|meat-?free|vleesvervanger\w*|"
                     r"veggie|tofu|tempeh|seitan|vega)\b")


def tijd(r):
    """De totale tijd in minuten (of None)."""
    t = r.get("total_min")
    if not t:
        t = (r.get("prep_min") or 0) + (r.get("cook_min") or 0) or None
    return int(t) if t else None


def bereken(r):
    """Labels voor een recept: {"soort": [...], "keuken": [...], "gang": [...], "dieet": [...]}"""
    titel = _norm(r.get("title"))
    meta = _norm(" ".join([r.get("category") or "", r.get("cuisine") or "", " ".join(r.get("keywords") or [])]))
    beschrijving = _norm(r.get("description"))
    ingr = _norm(" ".join(x for g in r.get("ingredient_groups") or [] for x in g.get("items") or []))
    alles = " ".join([titel, meta, ingr])
    alles = re.sub(r"vleesvervanger\w*|vegetarische? (?:gehakt|worst\w*|burger\w*)|vega (?:gehakt|burger\w*)", " ", alles)

    soort = [k for k, rx in _SOORT_RE.items() if rx.search(titel) or rx.search(meta)]
    if "risotto" in soort and "rijst" in soort:
        soort.remove("rijst")
    if {"gebak", "dessert"} & set(soort):
        soort = [s for s in soort if s not in ("rijst", "drankje")]  # "rice krispies", "coffee cake"
    if "lasagne" in titel or "lasagna" in titel:
        soort = [s for s in soort if s != "ovenschotel"] + ["ovenschotel"] if "pasta" in soort else soort

    keuken = []
    for k in KEUKENS:
        if _KEUKEN_NAAM[k].search(titel) or _KEUKEN_NAAM[k].search(meta):
            keuken.append(k)
    if not keuken:
        # Kenmerkende gerechten of ingrediënten: in de titel telt één, in de ingrediënten pas twee verschillende.
        scores = {}
        for k in KEUKENS:
            in_titel = len(set(m.group(0) for m in _KEUKEN_TEKEN[k].finditer(titel)))
            in_rest = len(set(m.group(0) for m in _KEUKEN_TEKEN[k].finditer(" ".join([meta, ingr, beschrijving]))))
            if in_titel or in_rest >= 2:
                scores[k] = 3 * in_titel + in_rest
        if scores:
            beste = max(scores.values())
            keuken = [k for k, v in scores.items() if v == beste or (v >= 3 and v >= beste - 1)][:2]

    gang = [k for k in GANGEN if _GANG_RE[k].search(meta)]
    if "hoofdgerecht" in gang and "nagerecht" in gang and not any(_SOORT_RE[s].search(titel) for s in ("gebak", "dessert")):
        gang.remove("nagerecht")
    if not gang:
        gang = [k for k in GANGEN if k in ("voorgerecht", "nagerecht", "ontbijt", "lunch") and _GANG_RE[k].search(titel)]
    if not gang:
        for s in soort:
            g = SOORT_GANG.get(s)
            if g and g not in gang:
                gang.append(g)
                break
    dieet = []
    latijns = sum(c.isascii() for c in titel + ingr) >= 0.8 * max(1, len(titel + ingr))  # anders weten we het niet zeker
    n_ingr = sum(len(g.get("items") or []) for g in r.get("ingredient_groups") or [])
    if not latijns:
        pass
    elif not _VLEES.search(alles) and not _VIS.search(alles) and (n_ingr >= 3 or _ZONDER.search(titel + " " + meta)):
        dieet.append("vegetarisch")
    elif _VIS.search(titel + " " + ingr) and not _VLEES.search(titel + " " + ingr):
        dieet.append("vis")
    elif _VLEES.search(titel + " " + ingr):
        dieet.append("vlees")
    return {"soort": soort[:4], "keuken": keuken[:2], "gang": gang[:2], "dieet": dieet}


def zoektekst(r):
    """Kort en klein: titel, ingrediënten (zonder hoeveelheden), keywords — om op te zoeken."""
    namen = []
    for g in r.get("ingredient_groups") or []:
        for x in g.get("items") or []:
            namen.append(re.sub(r"^[\d\s.,/½¼¾⅓⅔⅛-]*(?:[a-zA-Z.]{1,12}\s)?", "", x)[:40])
    stukken = [r.get("title") or "", " ".join(r.get("keywords") or []), r.get("category") or "", r.get("cuisine") or "",
               " ".join(namen)]
    return _norm(" ".join(stukken))[:900]


VERSIE = 2  # hoger zetten als bereken() beter wordt: dan worden oudere labels vanzelf opnieuw uitgerekend


def verouderd(lab):
    """Moeten deze labels (opnieuw) uitgerekend worden? Zelf aangepaste labels nooit."""
    return not isinstance(lab, dict) or (not lab.get("handmatig") and lab.get("v") != VERSIE)


def vul_aan(r):
    """Zet labels in het recept (tenzij je ze zelf hebt aangepast). Geeft het recept terug."""
    huidig = r.get("labels") if isinstance(r.get("labels"), dict) else None
    if huidig and huidig.get("handmatig"):
        return r
    r["labels"] = {**bereken(r), "v": VERSIE}
    return r


DIETEN = ["vegetarisch", "vegan", "vis", "vlees", "glutenvrij", "lactosevrij", "koolhydraatarm"]

# --------------------------------------------------------------------------- dobbelsteen
DOBBELSTEEN = ["voorgerecht", "hoofdgerecht", "nagerecht", "snack", "bakken"]


def dobbelsteen_past(keuze, lab):
    """Hoort een recept met deze labels bij wat je met de dobbelsteen wilt (voorgerecht, ..., bakken)?"""
    lab = lab if isinstance(lab, dict) else {}
    gang, soort = set(lab.get("gang") or []), set(lab.get("soort") or [])
    if keuze == "voorgerecht":  # een soep telt als voorgerecht, tenzij hij als hoofdgerecht te boek staat
        return "voorgerecht" in gang or ("soep" in gang and "hoofdgerecht" not in gang)
    if keuze == "bakken":
        return bool({"gebak", "brood"} & soort)
    return keuze in gang


def gerecht_sleutel(titel, url):
    """Hetzelfde gerecht bij meer mensen (dezelfde pagina, of zonder pagina dezelfde titel) krijgt dezelfde sleutel."""
    m = re.match(r"^https?://(?:www\.)?([^/?#]+)([^?#]*)", (url or "").strip(), re.I)
    if m:
        bron = "u:" + m.group(1).lower() + m.group(2).rstrip("/")
    else:
        bron = "t:" + re.sub(r"\s+", " ", _norm(titel)).strip()
    return hashlib.sha1(bron.encode("utf-8")).hexdigest()[:12]


def uit_tekst(tekst):
    """Labels die je zelf typt ("Italiaans, pasta, hoofdgerecht") netjes per soort; wat niet bekend is, telt als soort
    gerecht. De labels zijn dan handmatig: RecipAI rekent ze niet meer zelf uit."""
    uit = {"soort": [], "keuken": [], "gang": [], "dieet": [], "handmatig": True}
    keukens = {_norm(k): k for k in KEUKENS}
    for stuk in re.split(r"[,;·\n]+", tekst or ""):
        w = stuk.strip()
        if not w:
            continue
        n = _norm(w)
        if n in keukens:
            soort, waarde = "keuken", keukens[n]
        elif n in GANGEN:
            soort, waarde = "gang", n
        elif n in DIETEN:
            soort, waarde = "dieet", n
        elif n in SOORTEN:
            soort, waarde = "soort", n
        else:
            soort, waarde = "soort", w[:30]
        if waarde not in uit[soort]:
            uit[soort].append(waarde)
    for k in ("soort", "keuken", "gang", "dieet"):
        uit[k] = uit[k][:6]
    return uit
