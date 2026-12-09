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

    if not r["title"]:
        raise ValueError("recipe_no_title")
    return r


def summary(r):
    """Korte versie voor in de zijbalk."""
    return {"title": r.get("title", ""), "image": r.get("image", ""), "source_name": r.get("source_name", "")}
