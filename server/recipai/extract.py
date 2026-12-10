"""Een recept uit een webpagina halen, zonder externe bibliotheken.

Volgorde (de eerste die een bruikbaar recept geeft wint):
  1. JSON-LD (schema.org/Recipe): zo'n 90% van alle receptensites heeft dit.
  2. Microdata (itemtype=schema.org/Recipe): oudere sites.
  3. Heuristiek: kopjes als "Ingrediënten"/"Ingredients"/"Zutaten" met de lijst erna,
     en bekende klassen van recepten-plugins.
De AI-terugval (als die is ingesteld) staat in ai.py en krijgt de tekst van de pagina.
"""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

# ----------------------------------------------------------------------------- mini-DOM

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}
AUTO_CLOSE = {
    "p": {"p", "div", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"},
    "li": {"li"},
    "dt": {"dt", "dd"},
    "dd": {"dt", "dd"},
    "option": {"option"},
    "tr": {"tr"},
    "td": {"td", "th", "tr"},
    "th": {"td", "th", "tr"},
}
BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "section",
         "article", "header", "footer", "table", "blockquote", "dt", "dd", "figcaption", "main"}
SKIP_TEXT = {"script", "style", "noscript", "template", "svg", "iframe", "button", "select", "option"}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.parent = parent

    def get(self, name, default=""):
        v = self.attrs.get(name)
        return default if v is None else v

    def iter(self):
        stack = [self]
        while stack:
            n = stack.pop()
            yield n
            for c in reversed(n.children):
                if isinstance(c, Node):
                    stack.append(c)

    def text(self, sep=" "):
        out = []
        _collect_text(self, out, "\x1f" if sep == "\n" else sep)
        raw = _GRENS.sub(" ", "".join(out)).replace("\x1e", "").replace("\r", " ").replace("\n", " ")
        if sep == "\n":
            return clean(raw.replace("\x1f", "\n"))
        return clean_line(raw)

    def classes(self):
        return (self.get("class") + " " + self.get("id")).lower()


_GRENS = re.compile(r"(?<=\w)\x1e+(?=\w)")


def _collect_text(node, out, sep):
    vorig_element = False
    for c in node.children:
        if isinstance(c, str):
            out.append(c)
            vorig_element = False
        elif c.tag in SKIP_TEXT:
            continue
        else:
            if vorig_element:
                out.append("\x1e")  # grens tussen twee elementen: wordt een spatie als er aan beide kanten tekst staat
            if c.tag in BLOCK:
                out.append(sep)
            _collect_text(c, out, sep)
            if c.tag in BLOCK:
                out.append(sep)
            vorig_element = True


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        cur = self.stack[-1]
        closers = AUTO_CLOSE
        # <p><div> sluit de p; <li><li> sluit de eerste li, enz.
        for i in range(len(self.stack) - 1, 0, -1):
            t = self.stack[i].tag
            if t in closers and tag in closers[t]:
                del self.stack[i:]
                break
            if t in ("ul", "ol", "table", "div", "section", "article", "body"):
                break
        cur = self.stack[-1]
        node = Node(tag, {k.lower(): (v if v is not None else "") for k, v in attrs}, cur)
        cur.children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        cur = self.stack[-1]
        node = Node(tag, {k.lower(): (v if v is not None else "") for k, v in attrs}, cur)
        cur.children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def parse_html(text):
    b = TreeBuilder()
    try:
        b.feed(text)
        b.close()
    except Exception:  # noqa: BLE001  (kapotte HTML: gebruik wat we hebben)
        pass
    return b.root


# ----------------------------------------------------------------------------- tekst opschonen

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t   \r\f\v]+")
_JUNK_RE = re.compile(r"[▢☐☑☒​﻿]")


def clean(s):
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s)
    for _ in range(2):
        if "&" in s:
            s = html.unescape(s)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = _TAG_RE.sub(" ", s)
    s = _JUNK_RE.sub("", s)
    s = _WS_RE.sub(" ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def clean_line(s):
    return clean(s).replace("\n", " ").strip()


# ----------------------------------------------------------------------------- hulpfuncties

def parse_duration(v):
    """ISO 8601 (PT1H30M) of losse tekst ("20 min") naar minuten."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(v) if v > 0 else None
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("@value") or v.get("value") or ""
    s = str(v).strip().upper()
    m = re.match(r"^P(?:(\d+(?:[.,]\d+)?)D)?(?:T(?:(\d+(?:[.,]\d+)?)H)?(?:(\d+(?:[.,]\d+)?)M)?(?:(\d+(?:[.,]\d+)?)S)?)?$", s)
    if m and any(m.groups()):
        d, h, mi, sec = (float((g or "0").replace(",", ".")) for g in m.groups())
        total = round(d * 1440 + h * 60 + mi + sec / 60)
        return total or None
    low = s.lower()
    h = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:h|hr|hrs|hour|hours|uur|u|std|stunden?)\b", low)
    mi = re.search(r"(\d+)\s*(?:m|min|mins|minute|minutes|minuten|minuut)\b", low)
    total = 0
    if h:
        total += float(h.group(1).replace(",", ".")) * 60
    if mi:
        total += int(mi.group(1))
    if not h and not mi and re.fullmatch(r"\d+", low):
        total = int(low)
    return round(total) or None


def parse_yield(v):
    if v is None:
        return "", None
    vals = v if isinstance(v, list) else [v]
    vals = [clean_line(x) for x in vals if x not in (None, "")]
    if not vals:
        return "", None
    # Liefst de variant met tekst erbij ("4 porties"), anders het getal.
    text = next((x for x in vals if re.search(r"\d", x) and re.search(r"[a-zA-Z]", x)), vals[0])
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    servings = None
    if m:
        try:
            servings = float(m.group(0).replace(",", "."))
            servings = int(servings) if servings.is_integer() else servings
        except ValueError:
            servings = None
    if servings is not None and (servings <= 0 or servings > 500):
        servings = None
    return text, servings


def first_image(v, base_url=""):
    if not v:
        return ""
    if isinstance(v, list):
        for x in v:
            r = first_image(x, base_url)
            if r:
                return r
        return ""
    if isinstance(v, dict):
        return first_image(v.get("url") or v.get("contentUrl") or v.get("@id"), base_url)
    s = str(v).strip()
    if not s or s.startswith("data:"):
        return ""
    s = urljoin(base_url, s) if base_url else s
    return s if s.startswith(("http://", "https://")) else ""


def name_of(v):
    if not v:
        return ""
    if isinstance(v, list):
        names = [name_of(x) for x in v]
        return ", ".join(n for n in names if n)
    if isinstance(v, dict):
        return clean_line(v.get("name") or "")
    return clean_line(v)


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def keywords_of(v):
    out = []
    for x in as_list(v):
        if isinstance(x, str):
            out.extend(p.strip() for p in x.split(","))
    return [clean_line(k) for k in out if k and len(k) < 40][:12]


_HEADER_RE = re.compile(r"^[^\d½¼¾⅓⅔⅛]{2,60}:$")


def _explode(raw):
    """Eén regel die eigenlijk meerdere ingrediënten bevat (regeleinden of opsommingstekens) opsplitsen."""
    if not isinstance(raw, str):
        return [raw]
    txt = clean(raw)
    parts = [p.strip() for p in txt.split("\n") if p.strip()]
    if len(parts) > 1 and sum(1 for p in parts if len(p) <= 5 or not re.search(r"[^\W\d_]{3,}", p)) >= len(parts) / 3:
        parts = [" ".join(parts)]  # "6" / "oz." / "Mushrooms" is één ingrediënt
    out = []
    for p in parts:
        p = p.strip()
        if re.match(r"^[-•*▪]\s", p) and len(re.findall(r"\s[-•▪]\s", p)) >= 2:
            out.extend(x for x in re.split(r"(?:^|\s)[-•▪]\s", p) if x.strip())
        elif len(p) > 60 and len(re.split(r",\s*(?=[\d½¼¾⅓⅔⅛])", p)) >= 3:
            out.extend(x.strip() for x in re.split(r",\s*(?=[\d½¼¾⅓⅔⅛])", p) if x.strip())  # "125 ml melk, 1 tl azijn, 60 ml olie"
        else:
            out.append(p)
    return out or [txt]


def _strip_qty(line):
    return re.sub(r"^[\d\s.,/½¼¾⅓⅔⅛+\-–]*(?:[a-zA-Z]{1,12}\.?\s)?", "", line.lower()).strip()


def _drop_second_version(items):
    """Twee keer dezelfde ingrediënten met andere hoeveelheden (klein en groot recept): houd de eerste."""
    n = len(items)
    if n < 6 or n % 2:
        return items
    a, b = items[: n // 2], items[n // 2:]
    same = sum(1 for x, y in zip(a, b) if _strip_qty(x) == _strip_qty(y) and _strip_qty(x))
    return a if same >= 0.7 * len(a) else items


def split_ingredients(items):
    """Lijst met ingrediënt-regels naar groepen. "Voor de saus:" wordt een kopje."""
    flat = []
    for raw in items:
        if isinstance(raw, dict):
            raw = raw.get("text") or raw.get("name") or ""
        flat.extend(_explode(raw))
    flat = _drop_second_version([clean_line(x) for x in flat if isinstance(x, str) and clean_line(x)])
    groups = [{"name": "", "items": []}]
    # Kopjes in hoofdletters ("TO SERVE", "DRESSING"), maar alleen als de rest van de lijst dat niet is
    hoofdletters = [x for x in flat if re.search(r"[^\W\d_]{3}", x) and x.upper() == x and not _DIGIT.search(x)]
    for line in flat:
        if not line:
            continue
        if _HEADER_RE.match(line) or (line in hoofdletters and len(line) <= 30 and len(hoofdletters) <= max(1, len(flat) // 4)):
            groups.append({"name": line.rstrip(":：").strip(), "items": []})
            continue
        groups[-1]["items"].append(line)
    return [g for g in groups if g["items"]]


def _split_step_text(s):
    s = clean(s)
    if not s:
        return []
    if "\n" in s:
        parts = [p.strip() for p in s.split("\n")]
    elif re.search(r"(?:^|\s)(?:1[.):]|Step 1|Stap 1)\s", s) and re.search(r"\s(?:2[.):]|Step 2|Stap 2)\s", s):
        parts = re.split(r"\s(?=(?:\d{1,2}[.):]|Step \d+|Stap \d+)\s)", s)
    else:
        parts = [s]
    out = []
    for p in parts:
        p = re.sub(r"^(?:\d{1,2}[.):]|Step \d+[:.]?|Stap \d+[:.]?)\s*", "", p).strip()
        if p:
            out.append(p)
    return out


def instruction_groups(v):
    groups = [{"name": "", "steps": []}]

    def add(item, group):
        if item is None:
            return
        if isinstance(item, str):
            group["steps"].extend(_split_step_text(item))
            return
        if isinstance(item, list):
            for x in item:
                add(x, group)
            return
        if isinstance(item, dict):
            types = as_list(item.get("@type"))
            if "HowToSection" in types or ("itemListElement" in item and "text" not in item):
                g = {"name": clean_line(item.get("name") or ""), "steps": []}
                groups.append(g)
                add(item.get("itemListElement"), g)
                return
            text = item.get("text") or item.get("description") or item.get("name") or ""
            if isinstance(text, (list, dict)):
                add(text, group)
                return
            group["steps"].extend(_split_step_text(text))

    add(v, groups[0])
    out = [g for g in groups if g["steps"]]
    # Een sectie zonder naam vóór benoemde secties mag blijven; dubbele stappen eruit.
    for g in out:
        seen = set()
        uniq = []
        for st in g["steps"]:
            if st not in seen:
                seen.add(st)
                uniq.append(st)
        g["steps"] = uniq
    return out


def count_ingredients(r):
    return sum(len(g["items"]) for g in r.get("ingredient_groups", []))


def count_steps(r):
    return sum(len(g["steps"]) for g in r.get("instruction_groups", []))


def is_usable(r):
    return bool(r) and bool(r.get("title")) and count_ingredients(r) >= 1 and (count_steps(r) >= 1 or count_ingredients(r) >= 3)


def site_name(url):
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


# ----------------------------------------------------------------------------- JSON-LD

def _loads_lenient(s):
    s = s.strip()
    if s.startswith("<!--"):
        s = s[4:]
    if s.endswith("-->"):
        s = s[:-3]
    s = s.strip().rstrip(";")
    try:
        return json.loads(s, strict=False)
    except ValueError:
        pass
    s2 = re.sub(r",\s*([}\]])", r"\1", s)
    try:
        return json.loads(s2, strict=False)
    except ValueError:
        return None


def _is_recipe(obj):
    t = obj.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.split("/")[-1].lower() == "recipe" for x in types)


def _find_recipes(data, out, depth=0):
    if depth > 8:
        return
    if isinstance(data, list):
        for x in data:
            _find_recipes(x, out, depth + 1)
    elif isinstance(data, dict):
        if _is_recipe(data):
            out.append(data)
            return
        # Overal zoeken: sommige sites nesten het recept diep, of maken van @graph een genummerd object.
        for v in data.values():
            if isinstance(v, (dict, list)):
                _find_recipes(v, out, depth + 1)


def recipe_from_schema(obj, base_url, method):
    ingredients = obj.get("recipeIngredient") or obj.get("ingredients") or []
    if isinstance(ingredients, str):
        ingredients = [x for x in re.split(r"\n|<br\s*/?>", ingredients) if x.strip()]
    yield_text, servings = parse_yield(obj.get("recipeYield") or obj.get("yield"))
    notes = ""
    for key in ("recipeNotes", "notes"):
        if obj.get(key):
            notes = clean(obj.get(key) if isinstance(obj.get(key), str) else " ".join(map(str, as_list(obj.get(key)))))
    r = {
        "title": clean_line(obj.get("name") or obj.get("headline") or ""),
        "description": clean(obj.get("description") or "")[:1200],
        "image": first_image(obj.get("image") or obj.get("thumbnailUrl"), base_url),
        "author": name_of(obj.get("author")),
        "yield_text": yield_text,
        "servings": servings,
        "prep_min": parse_duration(obj.get("prepTime")),
        "cook_min": parse_duration(obj.get("cookTime")),
        "total_min": parse_duration(obj.get("totalTime")),
        "ingredient_groups": split_ingredients(as_list(ingredients)),
        "instruction_groups": instruction_groups(obj.get("recipeInstructions")),
        "category": name_of(as_list(obj.get("recipeCategory"))[:2]),
        "cuisine": name_of(as_list(obj.get("recipeCuisine"))[:2]),
        "keywords": keywords_of(obj.get("keywords")),
        "notes": notes,
        "method": method,
    }
    if not r["total_min"] and (r["prep_min"] or r["cook_min"]):
        r["total_min"] = (r["prep_min"] or 0) + (r["cook_min"] or 0)
    return r


_NEXT_F = re.compile(r"self\.__next_f\.push\((\[.*\])\)\s*;?\s*$", re.S)


def _jsonld_in_flight(root):
    """Next.js (app router) stuurt de pagina als 'flight'-stroom in scripts mee; daar zit de JSON-LD soms
    alleen als tekst in ({"@context": "https://schema.org", "@type": "Recipe", ...})."""
    stroom = []
    for n in root.iter():
        if n.tag == "script" and not n.get("src"):
            raw = "".join(c for c in n.children if isinstance(c, str))
            m = _NEXT_F.search(raw.strip()) if "__next_f" in raw else None
            if m:
                try:
                    stroom.extend(x for x in json.loads(m.group(1)) if isinstance(x, str))
                except ValueError:
                    continue
    tekst = "".join(stroom)
    uit = []
    dec = json.JSONDecoder(strict=False)
    for m in re.finditer(r'\{"@context"\s*:\s*"https?://schema\.org', tekst):
        try:
            obj, _ = dec.raw_decode(tekst, m.start())
        except ValueError:
            continue
        uit.append(obj)
    return uit


def from_jsonld(root, base_url):
    found = []
    for n in root.iter():
        if n.tag == "script" and "ld+json" in n.get("type").lower():
            raw = "".join(c for c in n.children if isinstance(c, str))
            data = _loads_lenient(raw)
            if data is not None:
                _find_recipes(data, found)
    if not found:
        for data in _jsonld_in_flight(root):
            _find_recipes(data, found)
    alle = [recipe_from_schema(obj, base_url, "jsonld") for obj in found]
    volledig = [r for r in alle if count_ingredients(r) >= 2 and count_steps(r) >= 1]
    if len(volledig) >= 2:
        # Meer recepten op één pagina: het recept waar de pagina over gaat (titel of adres), en anders het eerste.
        meta = page_meta(root)
        pagina = _words(" ".join([meta.get("og:title", ""), meta.get("title", ""), re.sub(r"[-_/]", " ", base_url or "")]))
        passend = [r for r in volledig if _words(r.get("title", "")) and
                   len(_words(r["title"]) & pagina) >= 0.6 * len(_words(r["title"]))]
        return passend[0] if len(passend) == 1 else volledig[0]
    best = None
    for r in alle:
        if best is None or (count_ingredients(r), count_steps(r)) > (count_ingredients(best), count_steps(best)):
            best = r
    return best


# ----------------------------------------------------------------------------- microdata

def _itemprop_value(n, base_url):
    if n.tag == "meta":
        return n.get("content")
    if n.tag in ("img", "source"):
        return urljoin(base_url, n.get("src") or n.get("data-src") or n.get("content"))
    if n.tag in ("a", "link"):
        return n.get("href") or n.text()
    if n.tag == "time":
        return n.get("datetime") or n.get("content") or n.text()
    if n.get("content"):
        return n.get("content")
    return n.text(sep="\n")


def from_microdata(root, base_url):
    scope = None
    for n in root.iter():
        if "itemscope" in n.attrs and "schema.org/recipe" in n.get("itemtype").lower():
            scope = n
            break
    if scope is None:
        loose = [n for n in root.iter() if n.get("itemprop") in ("recipeIngredient", "ingredients")]
        if len(loose) < 2:
            return None
        scope = root
    props = {}
    steps = []

    def walk(node, depth):
        for c in node.children:
            if not isinstance(c, Node):
                continue
            is_scope = "itemscope" in c.attrs
            names = c.get("itemprop").split()
            took_step = False
            for p in names:
                if p in ("recipeInstructions", "step") and is_scope:
                    steps.append(c.text(sep="\n"))
                    took_step = True
                elif depth == 0:
                    props.setdefault(p, []).append(_itemprop_value(c, base_url))
            if not took_step:
                walk(c, depth + (1 if is_scope else 0))

    walk(scope, 0)

    def one(k):
        v = props.get(k)
        return v[0] if v else None

    obj = {
        "name": one("name"),
        "description": one("description"),
        "image": props.get("image"),
        "author": one("author"),
        "recipeYield": one("recipeYield"),
        "prepTime": one("prepTime"),
        "cookTime": one("cookTime"),
        "totalTime": one("totalTime"),
        "recipeIngredient": (props.get("recipeIngredient") or []) + (props.get("ingredients") or []),
        "recipeInstructions": steps or props.get("recipeInstructions") or [],
        "recipeCategory": one("recipeCategory"),
        "recipeCuisine": one("recipeCuisine"),
    }
    if isinstance(obj["recipeInstructions"], list) and len(obj["recipeInstructions"]) == 1:
        obj["recipeInstructions"] = obj["recipeInstructions"][0]
    return recipe_from_schema(obj, base_url, "microdata")


# ----------------------------------------------------------------------------- heuristiek

ING_WORDS = (
    r"ingredi[eë]nt(?:en|s)?|ingredients?|benodigdheden|boodschappen(?:lijst)?|wat heb je nodig"
    r"|what you(?:'|’)ll need|you will need|zutaten|ingr[ée]dients?|ingredientes|ingredienti|ingrediente"
    r"|ingredi[eë]nser|ingredienser|hozzávalók|hozzavalok|suroviny|ingrediencie|ingredience|sk[łl]adniki"
    r"|sastojci|sestavine|malzemeler|ainekset|ainesosat|ингредиенты|інгредієнти|продукты|састојци"
    r"|υλικά|συστατικά|材料|食材|用料|재료|المكونات|מצרכים|bahan(?:-bahan)?|nguyên liệu|sangkap"
)
STEP_WORDS = (
    r"bereiding(?:swijze)?|werkwijze|instructions?|directions?|method|preparation|procedure|steps|zo maak je het|aan de slag"
    r"|zubereitung|anleitung|pr[ée]paration|[ée]tapes|instrucciones|preparaci[oó]n|elaboraci[oó]n|preparazione"
    r"|procedimento|modo de prepar[oa]|preparo|mod de preparare|how to make(?: it)?|fremgangsm[åa]de|tilberedning"
    r"|gör så här|elkészítés|elkeszites|postup|príprava|priprava|przygotowanie|spos[óo]b przygotowania|wykonanie"
    r"|priprema|postopek|hazırlanışı|yapılışı|valmistus|ohje|приготовление|способ приготовления|приготування"
    r"|εκτέλεση|οδηγίες|做法|步骤|作り方|手順|만드는 ?법|조리법|طريقة التحضير|אופן ההכנה|cara membuat|cách làm|paraan"
    r"|(?:recept|recipe|rezept|recette|ricetta|receta)(?=\s*:)"
)
# Kopjes van dingen die niet bij het recept zelf horen
JUNK_RE = re.compile(
    r"(?i)\b(?:click|klik|share|deel|delen|teilen|partager|condividi|compartir|print|afdrukken|drucken|imprimer|pinterest"
    r"|facebook|whatsapp|twitter|e-?mail|newsletter|nieuwsbrief|guarda|salva|save recipe|bewaar recept|jump to|ga naar)\b"
)
OTHER_RE = re.compile(
    r"tools?\b|equipment|utensil|ustensil|gereedschap|keukengerei|benodigd(?:heden)? materiaal|küchengeräte|tips?\b|tricks?"
    r"|storage|store|leftover|bewaren|bewaartips|aufbewahr|serve with|to serve with|serveer met|substitut|variation|variatie"
    r"|faq|frequently|veelgestelde|nutrition|voedingswaarde|nährwert|notes?\b|why (?:i|you)|related|more recipes|meer recepten"
    r"|reviews?|comments?|reacties|kommentare|make ahead|freez|invriezen"
    r"|helpful products|products? (?:used|mentioned|featured|i (?:use|love))|shop (?:this|the) (?:recipe|post|look)|gadgets?\b",
    re.I,
)
PANTRY_RE = re.compile(
    r"dans votre (?:cuisine|placard)|à avoir chez (?:vous|soi)|from your pantry|pantry(?: items| staples)?$|you(?:'|’)ll also need"
    r"|uit (?:je|de) (?:voorraad|keuken)kast|zelf (?:toevoegen|in huis)|wat je zelf (?:in huis )?hebt|aus deinem vorrat"
    r"|außerdem (?:benötigst|brauchst)|du brauchst außerdem|in deiner küche|en tu despensa|dalla tua dispensa",
    re.I,
)
ING_RE = re.compile(r"^[\W\d_]*(?:de\s+|the\s+|die\s+|les\s+|gli\s+|los\s+)?(?:" + ING_WORDS + r")(?!\w)", re.I)
STEP_RE = re.compile(r"^[\W\d_]*(?:de\s+|the\s+|die\s+|la\s+|les\s+)?"
                     r"(?:(?:cooking|baking|recipe|easy|detailed|full|step[- ]by[- ]step)\s+)?(?:" + STEP_WORDS + r")(?!\w)", re.I)
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "p", "div", "span", "dt", "header", "summary", "button", "label"}


_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")
# "1. Stap", "2) Stap", "3 - Stap", en in Chinees/Japans/Koreaans ook "1 把调味料...": een genummerde stap
_GENUMMERD = re.compile(r"^\d{1,2}\s*[-.)–:]\s*\S|^\d{1,2}\s+(?=[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])")


def _lengte(t):
    """Lengte van een tekst, waarbij Chinese, Japanse en Koreaanse tekens dubbel tellen (die zeggen per teken meer)."""
    return len(t) + len(_CJK.findall(t))


def _list_items(lst):
    items = []
    if lst.tag == "table":
        for tr in lst.iter():
            if tr.tag == "tr":
                if any(isinstance(x, Node) and x.tag == "table" for x in tr.iter() if x is not tr):
                    continue
                t = tr.text()
                if t:
                    items.append(t)
        return items
    for c in lst.children:
        if isinstance(c, Node) and c.tag == "li":
            t = c.text()
            if t:
                items.append(t)
        elif isinstance(c, Node) and c.tag in ("ul", "ol"):
            items.extend(_list_items(c))  # een lijst direct in een lijst (slordige HTML): de regels horen erbij
    return items


def _ancestors_text(n, levels=4):
    s = ""
    p = n
    for _ in range(levels):
        if p is None:
            break
        s += " " + p.classes()
        p = p.parent
    return s


def _ordered(root):
    out = []

    def walk(n):
        for c in n.children:
            if isinstance(c, Node):
                if c.tag in SKIP_TEXT or c.tag in ("nav", "footer", "aside"):
                    continue
                out.append(c)
                walk(c)

    walk(root)
    return out


QTY_START = re.compile(r"^\s*(?:\d|[½¼¾⅓⅔⅛]|een |één |a |an |one |two |half )", re.I)


def _quantity_list(lists):
    """Geen kopje gevonden: kies de lijst die het meest op ingrediënten lijkt (begint met hoeveelheden)."""
    best, best_score = None, 0
    for lst in lists:
        items = _list_items(lst)
        if not 3 <= len(items) <= 40 or sum(len(i) for i in items) / len(items) > 110:
            continue
        q = sum(1 for i in items if QTY_START.match(i)) / len(items)
        if q < 0.5:
            continue
        score = q * min(len(items), 15)
        if score > best_score:
            best, best_score = lst, score
    return best


def _row_text(n):
    parts = []

    def walk(x):
        own = "".join(c for c in x.children if isinstance(c, str)).strip()
        for c in x.children:
            if isinstance(c, str):
                if c.strip():
                    parts.append(c.strip())
            elif (c.tag not in SKIP_TEXT and c.tag not in ("input", "img", "svg", "form", "button", "select")
                  and c.get("role").lower() not in ("dialog", "tooltip")
                  and not re.search(r"tooltip|popover|tip__card|tippy|modal", c.get("class").lower())):
                walk(c)  # (uitklapbare tips en pop-ups bij een ingrediënt horen niet bij de regel)
        # Hoeveelheid met de eenheid in een data-attribuut (sites met een eenhedenknop)
        if own and re.fullmatch(r"[\d.,/½¼¾⅓⅔⅛ ]+", own):
            unit = next((v for k, v in x.attrs.items() if re.fullmatch(r"data-(?:[\w]+-)?unit", k) and v), "")
            if unit and not re.search(r"[a-zA-Z]", own):
                parts.append(unit)

    walk(n)
    t = clean_line(" ".join(parts))
    return re.sub(r"\s+([,.;:)])", r"\1", re.sub(r"\(\s+", "(", t))


def _row_ingredient_groups(root):
    """Ingrediënten als losse rijen (div's met een vinkje, of herhaalde blokken met 'ingredient' in de klasse).
    Staan er meer van zulke blokken naast elkaar, elk met een eigen kopje ("Voor het deeg", "Voor de crème"),
    dan worden dat groepen."""
    blokken = []
    for parent in root.iter():
        kids = [c for c in parent.children if isinstance(c, Node)]
        if not kids:
            continue
        rows, vinkjes = [], 0
        for c in kids:
            if c.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                continue  # een kopje in het blok is geen ingrediënt
            has_box = any(x.tag == "input" and x.get("type").lower() == "checkbox" for x in c.iter())
            cls = c.get("class").lower()
            inner = any("ingredient" in x.get("class").lower() for x in c.iter()
                        if x is not c and x.tag not in ("select", "option", "input", "button", "form", "label"))
            if any(x.tag in ("select", "button", "form") for x in c.iter()) and "ingredient" not in cls and not inner:
                continue  # bediening (porties, eenheden), tenzij het een ingrediënt met een knopje (tip, winkel) is
            if has_box or ("ingredient" in cls and "ingredients" not in cls.split()[:1]) or (inner and c.tag in ("div", "p", "span")):
                t = _row_text(c)
                if 0 < len(t) <= 140:
                    rows.append(t)
                    vinkjes += has_box
        if rows and len(rows) >= 0.6 * len(kids):
            blokken.append((parent, rows, vinkjes))
    hoofd = max((b for b in blokken if len(b[1]) >= 3 and len(b[0].children) >= 3), key=lambda b: len(b[1]), default=None)
    if hoofd is None:
        return []

    def voorouder(n, k):
        for _ in range(k):
            n = n.parent if n is not None and n.parent is not None else n
        return n

    familie = [hoofd]
    hoofd_id = {id(hoofd[0])}
    # Alleen losse blokken naast het hoofdblok: niet de onderdelen van een rij (hoeveelheid, naam) en niet een omhulsel
    los = [b for b in blokken if b[0] is not hoofd[0] and not _inside(b[0], hoofd_id) and not _inside(hoofd[0], {id(b[0])})]
    los = [b for b in los if not any(_inside(b[0], {id(c[0])}) for c in los if c is not b)]
    for k in (2, 3):
        anc = voorouder(hoofd[0], k)
        verwant = [b for b in los if _inside(b[0], {id(anc)}, levels=k + 1)
                   and (b[2] or (len(b[1]) >= 2 and sum(1 for x in b[1] if _DIGIT.search(x)) >= 0.5 * len(b[1])))]
        # Hetzelfde blok in andere eenheden (metrisch/imperial) of nog een keer verborgen: niet nog eens
        gezien = set(_words(" ".join(hoofd[1])))
        uniek = []
        for b in verwant:
            w = _words(" ".join(b[1]))
            if w and len(w & gezien) >= 0.7 * len(w):
                continue
            gezien |= w
            uniek.append(b)
        if uniek:
            familie = sorted([hoofd] + uniek, key=lambda b: _volgorde(b[0]))
            break
    groepen = []
    for parent, rows, _ in familie:
        for i, g in enumerate(split_ingredients(rows) or []):
            groepen.append({"name": g["name"] or (_blok_kopje(parent) if i == 0 else ""), "items": g["items"]})
    return groepen


def _volgorde(n):
    """Plek van een element in de pagina (om groepen in leesvolgorde te zetten)."""
    pad = []
    while n is not None and n.parent is not None:
        sibs = [c for c in n.parent.children if isinstance(c, Node)]
        pad.append(next((k for k, c in enumerate(sibs) if c is n), 0))
        n = n.parent
    return pad[::-1]


_PORTIES = re.compile(r"(?i)(serves|servings|portions?|porties|personen|yield|makes|portionen|personnes|raciones)\b")


def _blok_kopje(parent):
    """Het korte kopje vlak voor een blok rijen (in het blok zelf of een niveau hoger)."""
    for eerste in [c for c in parent.children if isinstance(c, Node)][:4]:
        if any(x.tag in ("input", "select", "button") for x in eerste.iter()):
            continue  # bediening bovenaan het blok (eenheden, porties)
        if eerste.tag in ("h1", "h2", "h3", "h4", "h5", "h6") and 0 < len(eerste.text()) <= 60:
            t = eerste.text()
            if (ING_RE.search(t) and len(t) < 25) or _PORTIES.match(t):
                return ""
            return t.rstrip(":：").strip()
        break
    n = parent
    for _ in range(2):
        if n is None or n.parent is None:
            break
        sibs = [c for c in n.parent.children if isinstance(c, Node)]
        i = next((k for k, c in enumerate(sibs) if c is n), 0)
        for c in reversed(sibs[:i]):
            t = c.text()
            if any(x.tag in ("input", "select", "button") for x in c.iter()) or _PORTIES.match(t):
                break  # bediening (aantal porties), geen kopje
            if c.tag in ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "p", "div", "span", "label") and 0 < len(t) <= 60:
                if ING_RE.search(t) and len(t) < 25:
                    return ""
                return t.rstrip(":：").strip()
            if t:
                break
        n = n.parent
    return ""


def _row_ingredients(root):
    return [x for g in _row_ingredient_groups(root) for x in g["items"]]


def _list_with_subgroups(first):
    """De gekozen lijst, plus lijsten die er direct op volgen met een tussenkopje ("Voor de saus")."""
    first_items = _list_items(first)
    if first_items and len(first_items[0]) < 40 and ING_RE.search(first_items[0]):
        first_items = first_items[1:]
    groups = split_ingredients(first_items)
    parent = first.parent
    if parent is None:
        return groups
    sibs = [c for c in parent.children if isinstance(c, Node)]
    if first not in sibs:
        return groups
    pending = ""
    for c in sibs[sibs.index(first) + 1:]:
        if re.search(r"equip|ustensil|utensil|material|tool|gerei|ger[äa]t", c.classes()):
            break
        if c.tag in ("ul", "ol"):
            items = _list_items(c)
            if items:
                groups.append({"name": pending, "items": items})
            pending = ""
            continue
        txt = c.text()
        if not txt:
            continue
        if STEP_RE.search(txt) and len(txt) < 60:
            break
        if len(txt) <= 60 and c.tag in ("p", "h3", "h4", "h5", "h6", "strong", "b", "div", "span", "dt"):
            pending = txt.rstrip(":：").strip()
            continue
        break
    return [g for g in groups if g["items"]]


def _inside(n, targets, levels=15):
    p = n.parent
    for _ in range(levels):
        if p is None:
            return False
        if id(p) in targets:
            return True
        p = p.parent
    return False


def _own_text(n):
    return clean_line("".join(c for c in n.children if isinstance(c, str)))


def _ingredient_like(items):
    return 1 <= len(items) <= 60 and sum(len(i) for i in items) / len(items) <= 70


_SERVEER = re.compile(r"^(?:to\s+)?serve\s+(?:with|on the side)|^for serving|^serveer met|^om te serveren|^zum servieren"
                     r"|^pour servir|^para servir|^per servire", re.I)


def _cluster(nodes, index, first):
    """De gekozen lijst plus aangrenzende ingrediëntlijstjes met korte tussenkopjes
    (bijv. "Voor de saus", of per afdeling: "Groente", "Voorraadkast", "Zuivel")."""
    first_items = _list_items(first)
    if first_items and len(first_items[0]) < 40 and ING_RE.search(first_items[0]):
        first_items = first_items[1:]
    main = split_ingredients(first_items) or [{"name": "", "items": first_items}]
    taken = {id(first)}
    before, after = [], []

    def heading_ok(t):
        return 0 < len(t) <= 50 and not STEP_RE.search(t) and not OTHER_RE.search(t) and not re.match(r"^\d+\s*[.)]", t)

    def in_list(n):
        p = n.parent
        for _ in range(15):
            if p is None:
                return False
            if p.tag in ("ul", "ol", "table") and id(p) not in taken:
                return True
            p = p.parent
        return False

    # Achteruit: lijstjes vóór de gekozen lijst, en het kopje van de gekozen lijst zelf
    cur = main
    j = index[id(first)] - 1
    steps = 0
    while j >= 0 and steps < 60:
        n = nodes[j]
        j -= 1
        if _inside(n, taken) or n.tag in ("li", "tr", "td") or in_list(n):
            continue  # binnen een lijst: telt niet mee als afstand
        steps += 1
        if n.tag in ("ul", "ol", "table"):
            if any(x.tag in ("ul", "ol") for x in n.iter() if x is not n):
                break
            items = _list_items(n)
            if not _ingredient_like(items) or re.search(r"menu|nav", n.classes()):
                break
            g = [{"name": "", "items": items}]
            before = g + before
            cur = g
            taken.add(id(n))
            steps = 0
            continue
        t = _own_text(n) or (n.text() if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b") else "")
        if not t:
            continue
        if ING_RE.search(t) and len(t) < 50:
            break
        if t.rstrip(":：").strip() == cur[0]["name"]:
            continue  # hetzelfde kopje, nog een keer in een omhullend element
        if heading_ok(t) and not cur[0]["name"]:
            cur[0]["name"] = t.rstrip(":：").strip()
            continue
        break
    # Vooruit
    pending = ""
    serveer = False
    j = index[id(first)] + 1
    steps = 0
    while j < len(nodes) and steps < 60:
        n = nodes[j]
        j += 1
        if _inside(n, taken) or n.tag in ("li", "tr", "td"):
            continue  # binnen een lijst: telt niet mee als afstand
        steps += 1
        if re.search(r"equip|ustensil|utensil|material|tool|gerei|ger[äa]t", n.classes()):
            break
        if n.tag in ("ul", "ol", "table"):
            if any(x.tag in ("ul", "ol") for x in n.iter() if x is not n):
                continue
            items = _list_items(n)
            if sum(1 for x in items if re.match(r"^[^:]{2,30}:\s*\S", x)) >= len(items) / 2:
                break  # "Bereidingstijd: 20 min, Porties: 4" is informatie, geen ingrediënten
            vorige = [x for g in main + after for x in g["items"]]
            woorden = _words(" ".join(items))
            if not pending and woorden and len(woorden & _words(" ".join(vorige))) >= 0.7 * len(woorden):
                taken.add(id(n))  # dezelfde ingrediënten in andere eenheden (metrisch/imperial/cups), zonder eigen kopje
                steps = 0
                continue
            aansluitend = (not pending and steps <= 2 and _ingredient_like(items)
                           and sum(1 for x in items if _DIGIT.search(x)) >= 0.5 * len(items))
            if aansluitend:
                (after or main)[-1]["items"].extend(items)  # een lijst die zonder kopje direct doorloopt
                taken.add(id(n))
                steps = 0
                continue
            if not _ingredient_like(items) or not pending:
                break
            if serveer and sum(1 for x in items if _DIGIT.search(x)) < 0.5 * len(items):
                break  # "Serveer met: rijst, naan" zijn suggesties; met hoeveelheden horen ze bij het recept
            after.append({"name": pending, "items": items})
            taken.add(id(n))
            pending = ""
            steps = 0
            continue
        t = _own_text(n) or (n.text() if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6", "strong", "b") else "")
        if not t:
            continue
        if t.rstrip(":：").strip() == pending:
            continue
        if heading_ok(t) and not pending:
            pending = t.rstrip(":：").strip()
            serveer = False
            continue
        if not pending and len(t) <= 40 and _SERVEER.search(t):
            pending, serveer = t.rstrip(":：").strip(), True
            continue
        break
    groups = before + main + after
    # Een groepsnaam die gewoon "Ingrediënten" is, is geen tussenkopje.
    for g in groups:
        if ING_RE.search(g["name"]) and len(g["name"]) < 30:
            g["name"] = ""
    return [g for g in groups if g["items"]]


_HTAGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_EDIT = re.compile(r"\s*\[\s*(?:edit|bewerken|bearbeiten|modifier|editar|modifica|edytuj)\s*\]\s*$", re.I)


def _kop_van(n):
    """Het kopje (h1-h6) waar dit element in zit, als dat er is."""
    p = n
    for _ in range(4):
        if p is None:
            return None
        if p.tag in _HTAGS:
            return p
        p = p.parent
    return None


def _nearest_heading(nodes, i, limit=25):
    for j in range(i - 1, max(-1, i - limit), -1):
        n = nodes[j]
        if n.tag in ("ul", "ol"):
            return ""
        kop = _kop_van(n)
        t = kop.text() if kop is not None else (_own_text(n) or (n.text() if n.tag in ("strong", "b") else ""))
        t = _EDIT.sub("", t or "")
        if t and len(t) < 80:
            return t
    return ""


def _step_lists_after(nodes, index, ing_list, ingredients, started=False):
    """Lijsten met zinnen na een gegeven lijst. Met started=True: alleen lijsten die er direct op volgen
    (een stappenlijst die per onderdeel opgesplitst is: "Saus", "Afwerking"); een nieuw hoofdstuk
    (h1/h2, "Tips", "Bewaren", ...) of een lap tekst ertussen betekent dat de bereiding klaar is."""
    ing_set = set(ingredients)
    out = []
    gap = 0
    eerste = index[id(ing_list)]
    einde_lijst = eerste + 1
    while einde_lijst < len(nodes) and _inside(nodes[einde_lijst], {id(ing_list)}):
        einde_lijst += 1
    for i in range(einde_lijst, len(nodes)):
        n = nodes[i]
        if n.tag not in ("ul", "ol"):
            gap += 1
            if started and gap > 40:
                break
            if started and n.tag in _HTAGS:
                t = _EDIT.sub("", n.text())
                if n.tag in ("h1", "h2") or OTHER_RE.search(t) or ING_RE.search(t) or JUNK_RE.search(t) or STEP_RE.search(t):
                    break
            if started and n.tag == "p" and len(n.text()) > 150:
                break
            continue
        its = _list_items(n)
        if not its or set(its) <= ing_set or any(x.tag in ("ul", "ol") for x in n.iter() if x is not n):
            continue
        if sum(1 for x in its if JUNK_RE.search(x)) >= len(its) / 2:
            continue
        head = _nearest_heading(nodes, i)
        avg = sum(map(_lengte, its)) / len(its)
        if OTHER_RE.search(head) or ING_RE.search(head) or re.search(r"menu|nav|footer|social|share|comment|review|related", n.classes()):
            if started:
                break
            continue
        if avg < 35:
            if started:
                break
            continue
        name = re.sub(r"^\d+\s*[.)]\s*", "", head).rstrip(":：").strip() if head and len(head) < 60 and not STEP_RE.search(head) else ""
        out.append({"name": name, "steps": its})
        started = True
        gap = 0
    return out


def from_heuristics(root, base_url, meta):
    nodes = _ordered(root)
    index = {id(n): i for i, n in enumerate(nodes)}
    lists = [n for n in nodes if n.tag in ("ul", "ol")]
    # Tabellen die als lijst gebruikt worden (rijen met korte tekst, geen tabel-in-tabel)
    for n in nodes:
        if n.tag == "table" and not any(x.tag == "table" for x in n.iter() if x is not n):
            rows = _list_items(n)
            if 3 <= len(rows) <= 60 and sum(len(r) for r in rows) / len(rows) < 120:
                lists.append(n)

    def best_list(class_words, heading_re, avoid=None, min_avg=0):
        best, best_score = None, 0
        for lst in lists:
            if lst is avoid:
                continue
            items = _list_items(lst)
            if not items or len(items) > 80:
                continue
            avg = sum(map(_lengte, items)) / len(items)
            if min_avg and avg < min_avg:
                continue
            if min_avg and sum(1 for i in items if re.match(r"^[^:]{2,30}:\s*\S.{0,30}$", i)) >= len(items) / 2:
                continue  # "Bereidingstijd: 30 min" is informatie, geen stap
            score = 0
            if re.search(class_words, _ancestors_text(lst, 2)):
                score += 6
            if len(items[0]) < 40 and heading_re.search(items[0]):
                score += 8  # het kopje staat in de lijst/tabel zelf
            # Kopje vlak voor de lijst?
            i = index[id(lst)]
            for j in range(i - 1, max(-1, i - 25), -1):
                h = nodes[j]
                if h.tag in ("ul", "ol"):
                    break
                if h.tag in HEADING_TAGS:
                    t = h.text()
                    if 0 < len(t) < 80 and heading_re.search(t):
                        score += 8
                        break
                    if h.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                        break  # het dichtstbijzijnde echte kopje beslist
            if score == 0:
                continue
            score += min(len(items), 15) * 0.3
            if heading_re is ING_RE:
                # Echte ingrediënten hebben meestal hoeveelheden; een lijstje losse namen (zoals "meer recepten met ...") niet.
                score += 5 * sum(1 for i in items if re.search(r"[\d½¼¾⅓⅔⅛]", i)) / len(items)
            if avg > 400:
                score -= 4
            if score > best_score:
                best, best_score = lst, score
        return best

    ing_list = best_list(r"ingr|zutat|benodigd|sk[lł]adnik|hozzaval", ING_RE)
    by_heading = ing_list is not None
    if ing_list is None:
        ing_list = _quantity_list(lists)
    step_list = best_list(r"instruction|direction|method|preparation|bereiding|werkwijze|zubereitung|steps", STEP_RE, avoid=ing_list, min_avg=30)

    ing_groups = _cluster(nodes, index, ing_list) if ing_list is not None else []
    ingredients = [i for g in ing_groups for i in g["items"]]
    if ing_groups:
        for lst in lists:
            if lst is ing_list or any(lst is x for x in []):
                continue
            i = index[id(lst)]
            for j in range(i - 1, max(-1, i - 8), -1):
                hd = nodes[j]
                if hd.tag in ("ul", "ol"):
                    break
                t = hd.text()
                if 0 < len(t) < 50 and PANTRY_RE.search(t):
                    extra = _list_items(lst)
                    if extra and all(len(x) < 80 for x in extra) and not any(extra == g["items"] for g in ing_groups):
                        ing_groups.append({"name": t.rstrip(":：").strip(), "items": extra})
                        ingredients += extra
                    break
    rij_groepen = _row_ingredient_groups(root)
    rows = [x for g in rij_groepen for x in g["items"]]
    if rows:
        dr = lambda xs: sum(1 for x in xs if re.search(r"[\d½¼¾⅓⅔⅛]", x)) / len(xs) if xs else 0  # noqa: E731
        if not ingredients or not by_heading or (len(rows) >= 0.7 * len(ingredients) and dr(rows) > dr(ingredients) + 0.3):
            ing_groups = rij_groepen  # (al per blok opgesplitst, met kopjes)
            ingredients = [i for g in ing_groups for i in g["items"]]
    steps = _list_items(step_list) if step_list is not None else []
    step_groups = []
    if steps:
        verder = _step_lists_after(nodes, index, step_list, ingredients + steps, started=True)
        if verder:
            head = _nearest_heading(nodes, index[id(step_list)])
            naam = head.rstrip(":：").strip() if head and len(head) < 60 and not STEP_RE.search(head) and not ING_RE.search(head) else ""
            step_groups = [{"name": naam, "steps": steps}] + verder
            steps = [x for g in step_groups for x in g["steps"]]

    # Geen lijst met stappen gevonden? Pak wat onder het kopje "Bereiding" staat: lijsten (met tussenkopjes
    # als "Saus" of "Afwerking"), of anders de alinea's.
    if ingredients and not steps:
        start_at = index[id(ing_list)] if ing_list is not None else 0
        for i, n in enumerate(nodes):
            if i < start_at:
                continue
            nt = n.text() if n.tag in HEADING_TAGS else ""
            if nt and (len(nt) < 80 if n.tag not in ("div", "span") else len(nt) < 30) and STEP_RE.search(nt):
                level = int(n.tag[1]) if re.fullmatch(r"h[1-6]", n.tag) else 2
                groepen, losse, genomen = [], [], set()
                for m in nodes[i + 1:i + 600]:
                    gevonden = groepen or losse
                    if re.fullmatch(r"h[1-6]", m.tag) and int(m.tag[1]) <= level and gevonden:
                        break
                    if gevonden and m.tag in HEADING_TAGS and len(m.text()) < 60 and (OTHER_RE.search(m.text()) or JUNK_RE.search(m.text())):
                        break  # "Tips", "Bewaren", "Delen"
                    if genomen and _inside(m, genomen):
                        continue
                    if m.tag in ("ul", "ol"):
                        its = _list_items(m)
                        info = sum(1 for x in its if re.match(r"^[^:]{2,30}:\s*\S.{0,30}$", x)) >= len(its) / 2  # "Bereidingstijd: 30 min"
                        if (its and not info and not any(x.tag in ("ul", "ol") for x in m.iter() if x is not m)
                                and sum(map(_lengte, its)) / len(its) >= 20 and not set(its) <= set(ingredients)
                                and not re.search(r"menu|nav|footer|social|share|comment|review|related", m.classes())):
                            head = _nearest_heading(nodes, index[id(m)])
                            naam = head.rstrip(":：").strip() if head and len(head) < 60 and not STEP_RE.search(head) and not ING_RE.search(head) else ""
                            groepen.append({"name": naam, "steps": its})
                        genomen.add(id(m))
                        continue
                    if m.tag == "p" and not _inside(m, genomen):
                        t = m.text()
                        vet = [c for c in m.children if not isinstance(c, str) or c.strip()]
                        if len(vet) == 1 and not isinstance(vet[0], str) and vet[0].tag in ("strong", "b"):
                            continue  # een vetgedrukt tussenkopje, geen stap
                        if _lengte(t) > 25 or (len(t) > 8 and _GENUMMERD.match(t)):
                            losse.append(t)
                    if sum(len(g["steps"]) for g in groepen) + len(losse) >= 60:
                        break
                tekst_lijsten = sum(len(x) for g in groepen for x in g["steps"])
                if groepen and tekst_lijsten >= sum(map(len, losse)):
                    step_groups = groepen
                    steps = [x for g in groepen for x in g["steps"]]
                elif losse:
                    steps = losse[:30]
                if steps:
                    break

    # Nog geen stappen? Lijsten met zinnen na de ingrediënten (niet onder "Tips", "Bewaren", ...).
    if ingredients and not steps and ing_list is not None:
        step_groups = _step_lists_after(nodes, index, ing_list, ingredients)
        steps = [x for g in step_groups for x in g["steps"]]

    # Nog steeds geen stappen? Neem de eerste reeks echte alinea's na de ingrediënten.
    if ingredients and not steps and ing_list is not None:
        last = ing_list
        i0 = index[id(last)]
        for m in nodes[i0 + 1:i0 + 400]:
            if m.tag in ("ul", "ol") and steps:
                break
            if m.tag in ("h1", "h2", "h3", "h4") and steps:
                break
            if m.tag == "p" and not any(isinstance(a, Node) and a.tag == "p" for a in m.children):
                t = m.text()
                if _lengte(t) > 40 or (len(t) > 8 and _GENUMMERD.match(t)):
                    steps.append(t)
                elif steps and len(t) > 0:
                    break
            if len(steps) >= 30:
                break

    if not ingredients:
        return None
    h1 = next((n.text() for n in nodes if n.tag == "h1" and 3 < len(n.text()) < 150
               and not re.fullmatch(r"(?i)navigation|menu|search|zoeken|suche|cookies?|home|recipes?|recepten|rezepte", n.text())), "")
    og = meta.get("og:title") or ""
    site = meta.get("og:site_name") or ""
    title = og if og and og.strip() != site.strip() else (h1 or meta.get("title", ""))
    return {
        "title": clean_line(title),
        "description": clean(meta.get("description", ""))[:600],
        "image": first_image(meta.get("og:image"), base_url),
        "author": "",
        "yield_text": "",
        "servings": None,
        "prep_min": None,
        "cook_min": None,
        "total_min": None,
        "ingredient_groups": ing_groups,
        "instruction_groups": step_groups or ([{"name": "", "steps": steps}] if steps else []),
        "category": "",
        "cuisine": "",
        "keywords": [],
        "notes": "",
        "method": "heuristic",
    }


# ----------------------------------------------------------------------------- JSON in app-pagina's

_ING_KEY = re.compile(r"ingredient", re.I)
_STEP_KEY = re.compile(r"instruction|steps?$|method|direction|preparation|procedure|bereiding|zubereitung", re.I)


def _json_blobs(root):
    """JSON-gegevens die moderne sites (Next.js, Nuxt, Inertia, ...) in de pagina meesturen."""
    out = []
    dec = json.JSONDecoder(strict=False)
    for n in root.iter():
        if n.tag == "script":
            t = n.get("type").lower()
            if "ld+json" in t:
                continue
            raw = "".join(c for c in n.children if isinstance(c, str)).strip()
            if len(raw) < 100 or "ngredient" not in raw:
                continue
            if "json" in t or raw[:1] in "{[":
                try:
                    out.append(dec.decode(raw))
                    continue
                except ValueError:
                    pass
            # window.__STATE__ = {...};
            for m in re.finditer(r"=\s*(?=[\[{])", raw):
                try:
                    obj, _ = dec.raw_decode(raw, m.end())
                    out.append(obj)
                except ValueError:
                    continue
                if len(out) > 20:
                    break
        for v in n.attrs.values():
            if v and len(v) > 200 and v.lstrip()[:1] in "{[" and "ngredient" in v:
                try:
                    out.append(dec.decode(v))
                except ValueError:
                    pass
    return out


def _txt(v):
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
        return str(int(f)) if f.is_integer() else str(round(f, 3)).rstrip("0").rstrip(".")
    if isinstance(v, dict):
        for k in ("name", "name_singular", "title", "label", "abbreviation", "text", "value"):
            if isinstance(v.get(k), (str, int, float)) and v.get(k) not in ("", None):
                return _txt(v[k])
    return ""


def _ing_line(x):
    if isinstance(x, str):
        return clean_line(x)
    if not isinstance(x, dict):
        return ""
    for k in ("text", "display", "displayText", "raw", "original", "originalText", "fullText", "full_text"):
        if isinstance(x.get(k), str) and re.search(r"[^\W\d_]", x[k]):
            return clean_line(x[k])
    amount = next((_txt(x[k]) for k in ("amount", "quantity", "qty", "amountText", "quantityText", "value") if x.get(k) not in (None, "")), "")
    unit = _txt(x.get("unit") or x.get("unitName") or x.get("measure") or "")
    name = _txt(x.get("ingredient") or x.get("name") or x.get("title") or x.get("product") or x.get("food") or "")
    extra = next((_txt(x[k]) for k in ("note", "notes", "comment", "suffix", "preparation", "description") if isinstance(x.get(k), str) and x.get(k)), "")
    prefix = _txt(x.get("prefix") or "")
    parts = [prefix, amount, unit, name]
    line = " ".join(p for p in parts if p)
    if extra and len(extra) < 80:
        line += ", " + extra
    return clean_line(line)


def _step_text(x):
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        for k in ("text", "description", "content", "body", "instruction", "html", "step", "value"):
            if isinstance(x.get(k), str) and len(x[k]) > 3:
                return x[k]
    return ""


def _recipe_from_obj(d):
    ing_key = next((k for k in d if _ING_KEY.search(k) and isinstance(d[k], list) and len(d[k]) >= 2), None)
    if not ing_key:
        return None
    groups = []
    flat = []
    for it in d[ing_key]:
        sub = None
        if isinstance(it, dict):
            sub = next((it[k] for k in it if _ING_KEY.search(k) and isinstance(it[k], list)), None)
        if sub is not None:
            items = [x for x in (_ing_line(y) for y in sub) if x]
            if items:
                groups.append({"name": clean_line(_txt(it.get("title") or it.get("name") or it.get("heading") or "")), "items": items})
        else:
            line = _ing_line(it)
            if line:
                flat.append(line)
    if flat:
        groups.insert(0, {"name": "", "items": flat})
    if sum(len(g["items"]) for g in groups) < 2:
        return None
    steps = []
    for k in d:
        if _STEP_KEY.search(k) and not _ING_KEY.search(k):
            v = d[k]
            if isinstance(v, str) and len(v) > 20:
                steps = _split_step_text(v)
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, dict) and any(isinstance(x.get(kk), list) for kk in ("steps", "items", "instructions")):
                        for kk in ("steps", "items", "instructions"):
                            for y in x.get(kk) or []:
                                steps.extend(_split_step_text(_step_text(y)))
                    else:
                        steps.extend(_split_step_text(_step_text(x)))
            if steps:
                break
    title = clean_line(_txt(d.get("title") or d.get("name") or d.get("headline") or ""))
    return {
        "title": title, "description": clean(d.get("description") if isinstance(d.get("description"), str) else "")[:1200],
        "image": first_image(d.get("image") or d.get("imageUrl") or d.get("image_url") or d.get("thumbnail")),
        "ingredient_groups": groups, "instruction_groups": [{"name": "", "steps": steps}] if steps else [],
        "method": "json",
    }


def from_json_blobs(root):
    best = None
    budget = [200000]

    def walk(o, depth):
        nonlocal best
        if depth > 30 or budget[0] <= 0:
            return
        budget[0] -= 1
        if isinstance(o, dict):
            r = _recipe_from_obj(o)
            if r and (best is None or (count_steps(r) > 0, count_ingredients(r)) > (count_steps(best) > 0, count_ingredients(best))):
                best = r
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(o, str) and len(o) > 200 and o.lstrip()[:1] in "{[" and "ngredient" in o:
            try:
                walk(json.loads(o, strict=False), depth + 1)
            except ValueError:
                pass

    for b in _json_blobs(root):
        walk(b, 0)
    return best


# ----------------------------------------------------------------------------- meta en paginatekst

def page_meta(root):
    meta = {}
    for n in root.iter():
        if n.tag == "meta":
            key = (n.get("property") or n.get("name")).lower()
            if key in ("og:title", "og:image", "og:site_name", "description", "og:description", "twitter:image", "author") and n.get("content"):
                meta.setdefault(key, n.get("content"))
        elif n.tag == "title" and "title" not in meta:
            meta["title"] = n.text()
        elif n.tag == "html" and n.get("lang"):
            meta.setdefault("lang", n.get("lang").split("-")[0].lower())
    if "description" not in meta and "og:description" in meta:
        meta["description"] = meta["og:description"]
    if "og:image" not in meta and "twitter:image" in meta:
        meta["og:image"] = meta["twitter:image"]
    return meta


def page_text(root, limit=24000):
    """Leesbare tekst van de pagina, voor de AI-terugval."""
    body = None
    for tag in ("article", "main"):
        cand = [n for n in root.iter() if n.tag == tag]
        cand = [c for c in cand if len(c.text()) > 400]
        if cand:
            body = max(cand, key=lambda c: len(c.text()))
            break
    if body is None:
        body = next((n for n in root.iter() if n.tag == "body"), root)
    lines = []

    def walk(n):
        for c in n.children:
            if isinstance(c, str):
                if c.strip():
                    lines.append(c)
                continue
            if c.tag in SKIP_TEXT or c.tag in ("nav", "footer", "aside", "header"):
                continue
            if c.tag == "li":
                lines.append("\n- ")
            elif c.tag in BLOCK:
                lines.append("\n")
            walk(c)

    walk(body)
    text = clean("".join(lines))
    return text[:limit]


# ----------------------------------------------------------------------------- ingang

def getal_los(regel):
    """Een hoeveelheid die aan het woord erna vastzit, los: "2uien" -> "2 uien" (maar "100g" blijft)."""
    return re.sub(r"^(\d+(?:[.,]\d+)?|[½¼¾⅓⅔⅛])(?=[^\W\d_]{2,})", r"\1 ", regel)


def finalize(r, url, meta):
    r = dict(r)
    r["source_url"] = url or ""
    r["source_name"] = clean_line(meta.get("og:site_name", "")) if meta else ""
    if url and not r["source_name"]:
        r["source_name"] = site_name(url)
    if not r.get("image") and meta:
        r["image"] = first_image(meta.get("og:image"), url)
    if not r.get("description") and meta:
        r["description"] = clean(meta.get("description", ""))[:600]
    if not r.get("title") and meta:
        r["title"] = clean_line(meta.get("og:title") or meta.get("title") or "")
    # Titels als "Lasagne - Recept | Site" inkorten
    t = r.get("title", "")
    for _ in range(3):
        voor = t
        for sep in (" | ", " │ ", " ｜ ", " ¦ ", " – ", " — ", " - ", " :: ", " • ", " · "):
            if sep in t and len(t) > 30:
                head, tail = t.rsplit(sep, 1)
                sn = (r.get("source_name") or "").lower()
                if len(tail) < 40 and (not sn or tail.lower().strip() in sn or sn in tail.lower() or len(tail.split()) <= 3):
                    t = head.strip()
        if t == voor:
            break
    t = re.sub(r"(?i)\s*[-–|:]\s*(?:recept|recipe|rezept|recette|ricetta|receta)$", "", t).strip() or t
    if len(t.split()) >= 4:
        t = re.sub(r"\s+(?:Recipe|Recept|Rezept)$", "", t)  # "Best Banana Bread Recipe" -> "Best Banana Bread"
    r["title"] = t
    r["title"] = r.get("title", "")[:200]
    for g in r.get("ingredient_groups") or []:
        g["items"] = [getal_los(x) for x in g.get("items") or []]
    # Stappen die zelf al genummerd zijn ("1 Was het vlees", "2 Marineer ..."): het nummer toont de app al
    for g in r.get("instruction_groups") or []:
        st = g.get("steps") or []
        if len(st) >= 2 and all(re.match(rf"{i + 1}\s+[^\W\d_]", x) for i, x in enumerate(st)):
            g["steps"] = [re.sub(r"^\d+\s+", "", x) for x in st]
    r.setdefault("notes", "")
    for key in ("author", "yield_text", "category", "cuisine", "description"):
        r.setdefault(key, "")
    for key in ("servings", "prep_min", "cook_min", "total_min"):
        r.setdefault(key, None)
    r.setdefault("keywords", [])
    r.setdefault("ingredient_groups", [])
    r.setdefault("instruction_groups", [])
    return r


def _words(s):
    return set(re.findall(r"[^\W\d_]{3,}", s.lower()))


def _richer(heur, r):
    """Is de zichtbare lijst op de pagina vollediger dan de meegestuurde gegevens (zelfde ingrediënten, meer tekst)?"""
    a = [i for g in r.get("ingredient_groups", []) for i in g["items"]]
    b = [i for g in heur.get("ingredient_groups", []) for i in g["items"]]
    if not a or not b or abs(len(a) - len(b)) > max(1, len(a) // 10):
        return False
    def stam(ws):  # enkelvoud/meervoud en getallen maken niet uit ("2 stalk" tegen "2 stalks (30 g)")
        return {re.sub(r"e$", "", re.sub(r"s$", "", w)) if len(w) > 3 else w for w in ws}
    wa, wb = stam(_words(" ".join(a))), stam(_words(" ".join(b)))
    if not wa or len(wa & wb) < 0.9 * len(wa):
        return False
    return sum(len(x) for x in b) > 1.15 * sum(len(x) for x in a)


_DIGIT = re.compile(r"[\d½¼¾⅓⅔⅛]")


def _digit_ratio(r):
    items = [i for g in r.get("ingredient_groups", []) for i in g["items"]]
    return sum(1 for i in items if _DIGIT.search(i)) / len(items) if items else 0.0


_NAME_QTY = re.compile(r"^([^\d,]{2,80}?)\s*,\s*((?:\d|[½¼¾⅓⅔⅛]).{0,40})$")


_NAME_QTY_END = re.compile(
    r"^([^\d]{2,80}?)\s+((?:\d+(?:[.,/]\d+)?|[½¼¾⅓⅔⅛])(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*"
    r"(?:[a-zA-Zàâçéèêëîïôûùüÿñæœäöüß.]{1,12}\.?)?)\s*$"
)


def reorder_name_qty(r):
    """Sommige sites schrijven "melk, 500 ml" of "Latte intero 200 ml".
    Als (bijna) het hele recept zo is, draaien we het om: "500 ml melk"; dan kan RecipAI de maten omrekenen."""
    items = [i for g in r.get("ingredient_groups", []) for i in g["items"]]
    if len(items) < 2:
        return r
    for rx in (_NAME_QTY, _NAME_QTY_END):
        if sum(1 for i in items if rx.match(i)) / len(items) >= 0.6 and sum(1 for i in items if re.match(r"^\s*[\d½¼¾⅓⅔⅛]", i)) / len(items) < 0.3:
            for g in r["ingredient_groups"]:
                out = []
                for i in g["items"]:
                    m = rx.match(i)
                    out.append(f"{m.group(2).strip()} {m.group(1).strip()}" if m else i)
                g["items"] = out
            return r
    return r


def _text_fallback(root):
    """Laatste redmiddel: de leesbare tekst van de pagina, met kopjes als "Ingrediënten" en "Bereiding"."""
    text = page_text(root, limit=60000)
    lines = [ln.strip(" -•*\t") for ln in text.split("\n")]
    lines = [ln for ln in lines if ln]
    ing_i = next((i for i, x in enumerate(lines) if len(x) < 40 and ING_RE.search(x)), None)
    if ing_i is None:
        return None
    step_i = next((i for i in range(ing_i + 2, min(len(lines), ing_i + 120)) if len(lines[i]) < 40 and STEP_RE.search(lines[i])), None)
    if step_i is None:
        return None
    ingredients = [x for x in lines[ing_i + 1:step_i] if len(x) < 160]
    groepen = [{"name": "", "steps": []}]
    genummerd = False
    for x in lines[step_i + 1:step_i + 80]:
        nummer = re.match(r"^\d{1,2}\s*[.)、:]\s*\S", x)
        genummerd = genummerd or bool(nummer)
        al_stappen = any(g["steps"] for g in groepen)
        if x.endswith(":") and len(x) <= 30 and not nummer and not STEP_RE.search(x) and not ING_RE.search(x):
            groepen.append({"name": x.rstrip(":：").strip(), "steps": []})  # tussenkopje ("Deeg:", "Vulling:")
            continue
        if len(x) < 25 and al_stappen:
            break
        if genummerd and not nummer and len(x) > 60 and al_stappen:
            break  # na genummerde stappen: een gewone lap tekst hoort er niet meer bij
        if len(x) >= 12:
            groepen[-1]["steps"].append(re.sub(r"^\d{1,2}\s*[.)、:]?\s*", "", x))
    groepen = [g for g in groepen if g["steps"]]
    if len(ingredients) < 2 or not groepen or len(ingredients) > 60:
        return None
    return {"title": "", "ingredient_groups": split_ingredients(ingredients),
            "instruction_groups": groepen, "method": "text"}


def _stappen_aanvullen(r, root):
    """Sommige sites geven in hun receptgegevens alleen de titels van de stappen ("Cook the chard", "Serve"),
    terwijl de pagina de hele uitleg toont. Zoek per titel het blok op de pagina en neem de uitleg daaruit over."""
    titels = [x for g in r.get("instruction_groups") or [] for x in g["steps"]]
    if not (2 <= len(titels) <= 15) or sum(map(len, titels)) / len(titels) > 45 or any(len(t) > 70 for t in titels):
        return
    gewoon = {}
    for n in _ordered(root):
        if n.tag in ("p", "h2", "h3", "h4", "h5", "h6", "div", "span", "strong", "b", "dt", "li", "header"):
            t = n.text()
            if 0 < len(t) <= 80:
                gewoon.setdefault(t.lower().rstrip(":. "), []).append(n)
    groepen = []
    for k, titel in enumerate(titels):
        volgende = titels[k + 1].lower() if k + 1 < len(titels) else None
        beste = None
        for n in gewoon.get(titel.lower().rstrip(":. "), []):
            p = n.parent
            for _ in range(3):
                if p is None:
                    break
                tekst = p.text("\n")
                if volgende and volgende in tekst.lower():
                    break  # te ver: dit blok bevat ook de volgende stap
                if len(tekst) > len(titel) + 40:
                    regels = [x for x in tekst.split("\n") if x.strip()]
                    if regels and regels[0].strip().lower().rstrip(":. ").endswith(titel.lower().rstrip(":. ")):
                        regels = regels[1:]
                    regels = [x for x in regels if not re.fullmatch(r"\d{1,2}[.)]?", x.strip())]
                    if regels and (beste is None or len(" ".join(regels)) > len(" ".join(beste))):
                        beste = regels
                    break
                p = p.parent
        if not beste or len(" ".join(beste)) > 4000:
            return
        groepen.append({"name": titel, "steps": beste})
    if sum(len(" ".join(g["steps"])) for g in groepen) >= 3 * sum(map(len, titels)):
        r["instruction_groups"] = groepen


def extract_recipe(html_text, url):
    """Geeft (recept of None, root, meta) terug."""
    root = parse_html(html_text)
    meta = page_meta(root)
    structured = None
    for fn in (from_jsonld, from_microdata):
        r = fn(root, url)
        if r and r.get("title"):
            structured = r
            break
    heur = from_heuristics(root, url, meta)
    if structured is not None:
        r = dict(structured)
        if heur:
            # Gaten in de gestructureerde gegevens vullen met wat er op de pagina zelf staat.
            if count_ingredients(heur) and (
                not count_ingredients(r)
                or (_digit_ratio(r) < 0.25 and _digit_ratio(heur) >= 0.5 and count_ingredients(heur) >= 0.7 * count_ingredients(r))
            ):
                r["ingredient_groups"] = heur["ingredient_groups"]
            if not count_steps(r) and count_steps(heur):
                r["instruction_groups"] = heur["instruction_groups"]
            hs = [x for g in heur.get("instruction_groups", []) for x in g["steps"]]
            rs = [x for g in r.get("instruction_groups", []) for x in g["steps"]]
            if len(rs) == 1 and len(rs[0]) < 300 and len(hs) >= 2 and len(_words(rs[0]) & _words(" ".join(hs))) < 0.5 * max(1, len(_words(rs[0]))):
                r["instruction_groups"] = heur["instruction_groups"]
            elif len(rs) == 1 and len(rs[0]) >= 300 and len(hs) >= 3 and len(_words(rs[0]) & _words(" ".join(hs))) >= 0.6 * len(_words(rs[0])):
                r["instruction_groups"] = heur["instruction_groups"]  # dezelfde bereiding, maar netjes per stap
            ri = [x for g in r.get("ingredient_groups", []) for x in g["items"]]
            if len(ri) == 1 and len(ri[0]) > 120 and count_ingredients(heur) >= 3:
                r["ingredient_groups"] = heur["ingredient_groups"]  # alles aan elkaar geplakt in de bron
            if _richer(heur, r):
                r["ingredient_groups"] = heur["ingredient_groups"]
        _stappen_aanvullen(r, root)
        if not count_ingredients(r) or not count_steps(r):
            jb = from_json_blobs(root)
            if jb:
                if not count_ingredients(r) and count_ingredients(jb):
                    r["ingredient_groups"] = jb["ingredient_groups"]
                if not count_steps(r) and count_steps(jb):
                    r["instruction_groups"] = jb["instruction_groups"]
        r = finalize(reorder_name_qty(r), url, meta)
        if is_usable(r):
            return r, root, meta
    if heur is None:
        heur = from_heuristics(root, url, meta)
    if heur:
        r = finalize(reorder_name_qty(heur), url, meta)
        if is_usable(r):
            return r, root, meta
    jb = from_json_blobs(root)
    if jb:
        if not jb["title"]:
            jb["title"] = (structured or {}).get("title") or ""
        r = finalize(reorder_name_qty(jb), url, meta)
        if is_usable(r):
            return r, root, meta
    tf = _text_fallback(root)
    if tf:
        h1 = next((n.text() for n in root.iter() if n.tag == "h1"), "")
        tf["title"] = h1 if 0 < len(h1) < 150 else ""
        r = finalize(reorder_name_qty(tf), url, meta)
        if is_usable(r):
            return r, root, meta
    return None, root, meta


# ----------------------------------------------------------------------------- geplakte tekst

def extract_from_text(text):
    """Een recept uit platte tekst (als een site ons blokkeert en je de tekst plakt)."""
    lines = [clean_line(x) for x in (text or "").splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return None
    title = lines[0][:200]
    ing_i = next((i for i, x in enumerate(lines) if len(x) < 50 and ING_RE.search(x)), None)
    step_i = next((i for i, x in enumerate(lines) if len(x) < 50 and STEP_RE.search(x) and (ing_i is None or i > ing_i)), None)
    qty_re = re.compile(r"^(?:[-•*▪]\s*)?(?:\d|½|¼|¾|⅓|⅔|⅛|een |a |an |one |some |snufje|pinch)", re.I)
    ingredients, steps, desc = [], [], ""
    if ing_i is not None:
        end = step_i if step_i is not None else len(lines)
        ingredients = lines[ing_i + 1:end]
        if step_i is not None:
            steps = lines[step_i + 1:]
        if ing_i > 1:
            desc = " ".join(lines[1:ing_i])
    else:
        body = lines[1:]
        ingredients = [x for x in body if qty_re.match(x) and len(x) < 120]
        steps = [x for x in body if x not in ingredients and len(x) > 30]
    ingredients = [re.sub(r"^[-•*▪]\s*", "", x) for x in ingredients]
    steps = [re.sub(r"^(?:\d{1,2}[.)]|[-•*▪])\s*", "", x) for x in steps]
    r = {
        "title": title,
        "description": desc[:600],
        "image": "",
        "ingredient_groups": split_ingredients(ingredients),
        "instruction_groups": [{"name": "", "steps": [s for s in steps if s]}] if steps else [],
        "method": "text",
    }
    r = finalize(r, "", {})
    return r if is_usable(r) else None
