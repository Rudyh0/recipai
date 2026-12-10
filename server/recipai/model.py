"""Het receptformaat van RecipAI, en het controleren van alles wat binnenkomt."""

import re

from .extract import clean, clean_line

LIMITS = {
    "title": 200,
    "description": 2000,
    "image": 2048,
    "source_url": 2048,
    "source_name": 120,
    "author": 160,
    "yield_text": 80,
    "category": 120,
    "cuisine": 120,
    "notes": 6000,
    "method": 20,
    "lang": 8,
    "translated_from": 8,
    "via": 40,  # "archief:2025-03-12" (kopie uit het Internet Archive) of "eigen-browser" (doorgestuurd)
}
MAX_GROUPS = 30
MAX_ITEMS = 200
MAX_LINE = 600
MAX_STEP = 3000


def _num(v, lo, hi):
    if v in (None, ""):
        return None
    try:
        f = float(str(v).replace(",", "."))
    except ValueError:
        return None
    if not (lo <= f <= hi):
        return None
    return int(f) if f.is_integer() else round(f, 2)


def _url(v):
    s = clean_line(v)[:2048]
    return s if re.match(r"^https?://", s, re.I) else ""


def sanitize_recipe(obj):
    """Maak van willekeurige JSON een geldig recept. Gooit ValueError als er niets bruikbaars in zit."""
    if not isinstance(obj, dict):
        raise ValueError("recipe_invalid")
    r = {}
    for key, limit in LIMITS.items():
        v = obj.get(key) or ""
        if key in ("description", "notes"):
            r[key] = clean(v)[:limit]
        else:
            r[key] = clean_line(v)[:limit]
    r["image"] = _url(obj.get("image"))
    r["source_url"] = _url(obj.get("source_url"))
    r["servings"] = _num(obj.get("servings"), 0.1, 500)
    for key in ("prep_min", "cook_min", "total_min"):
        v = _num(obj.get(key), 0, 60 * 24 * 14)
        r[key] = int(v) if v else None
    kws = obj.get("keywords") or []
    r["keywords"] = [clean_line(k)[:40] for k in kws if isinstance(k, str) and k.strip()][:12] if isinstance(kws, list) else []

    groups = []
    for g in (obj.get("ingredient_groups") or [])[:MAX_GROUPS]:
        if not isinstance(g, dict):
            continue
        items = [clean_line(x)[:MAX_LINE] for x in (g.get("items") or [])[:MAX_ITEMS] if isinstance(x, (str, int, float))]
        items = [x for x in items if x]
        if items:
            groups.append({"name": clean_line(g.get("name") or "")[:120], "items": items})
    r["ingredient_groups"] = groups

    igroups = []
    for g in (obj.get("instruction_groups") or [])[:MAX_GROUPS]:
        if not isinstance(g, dict):
            continue
        steps = [clean(x)[:MAX_STEP] for x in (g.get("steps") or [])[:MAX_ITEMS] if isinstance(x, (str, int, float))]
        steps = [x for x in steps if x]
        if steps:
            igroups.append({"name": clean_line(g.get("name") or "")[:120], "steps": steps})
    r["instruction_groups"] = igroups

    lab = obj.get("labels")
    if isinstance(obj.get("labels_tekst"), str):
        # Zelf getypt in de editor: per soort verdelen (en dan niet meer zelf uitrekenen)
        from .labels import uit_tekst
        lab = uit_tekst(obj["labels_tekst"][:400])
    if isinstance(lab, dict):
        schoon = {}
        for k in ("soort", "keuken", "gang", "dieet"):
            v = lab.get(k) or []
            if isinstance(v, list):
                schoon[k] = [clean_line(x)[:30] for x in v if isinstance(x, str) and x.strip()][:6]
        if lab.get("handmatig") is True:
            schoon["handmatig"] = True
        r["labels"] = schoon

    if not r["title"]:
        raise ValueError("recipe_no_title")
    return r


def summary(r):
    """Korte versie voor in de zijbalk."""
    return {"title": r.get("title", ""), "image": r.get("image", ""), "source_name": r.get("source_name", "")}


MAX_GANGEN = 12


def sanitize_diner(obj):
    """Een diner: titel, voor hoeveel personen, de gangen (elk met een recept), en de boodschappenlijst
    (wat je al hebt afgevinkt en wat je zelf toevoegde)."""
    if not isinstance(obj, dict):
        raise ValueError("diner_invalid")
    d = {"titel": clean_line(obj.get("titel") or "")[:120]}
    p = _num(obj.get("personen"), 1, 100)
    d["personen"] = int(p) if p else None
    gangen = []
    for g in (obj.get("gangen") or [])[:MAX_GANGEN]:
        if not isinstance(g, dict):
            continue
        gang = {"naam": clean_line(g.get("naam") or "")[:40], "recept": None, "recept_id": None,
                "bron": clean_line(g.get("bron") or "")[:2048]}
        if g.get("recept"):
            try:
                gang["recept"] = sanitize_recipe(g["recept"])
            except ValueError:
                gang["recept"] = None
        rid = str(g.get("recept_id") or "")
        if re.fullmatch(r"[A-Za-z0-9]{4,24}", rid):
            gang["recept_id"] = rid
        gangen.append(gang)
    d["gangen"] = gangen
    afg = obj.get("afgevinkt") or []
    d["afgevinkt"] = [clean_line(x)[:160] for x in afg if isinstance(x, str) and x.strip()][:600] if isinstance(afg, list) else []
    extra = []
    for x in (obj.get("extra") or [])[:100]:
        if isinstance(x, dict):
            naam = clean_line(x.get("naam") or "")[:160]
            sleutel = clean_line(x.get("sleutel") or "")[:60]
            if naam and sleutel:
                extra.append({"naam": naam, "sleutel": sleutel})
    d["extra"] = extra
    d["notities"] = clean(obj.get("notities") or "")[:4000]
    if not d["titel"]:
        d["titel"] = "Diner"
    return d
