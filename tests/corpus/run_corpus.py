"""Test RecipAI op echte, opgeslagen receptpagina's uit het recipe-scrapers-project.

  python3 tests/corpus/run_corpus.py PAD/NAAR/recipe-scrapers/tests/test_data [aantal] [seed] [ronde]
  python3 tests/corpus/run_corpus.py PAD/NAAR/testcorpus [aantal] [seed] [ronde] --alle-paginas

Met --alle-paginas (voor het live testcorpus uit lab/corpus.py, meerdere pagina's per site) krijgt elke ronde
nieuwe pagina's: per ronde hoogstens één pagina per site, en geen pagina komt in twee rondes voor.
"""
import difflib, glob, json, os, random, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "server"))
from recipai.extract import extract_recipe  # noqa: E402

alle_paginas = "--alle-paginas" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]
root = args[0]
n = int(args[1]) if len(args) > 1 else 100
seed = int(args[2]) if len(args) > 2 else 2026
ronde = int(args[3]) if len(args) > 3 else 1  # ronde 2 = de volgende 100 sites, enz.

def norm(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip().lower()
    return re.sub(r"[^\w ]", "", s)

def overlap(expected, got):
    """Welk deel van de verwachte regels vinden we (ongeveer) terug?"""
    if not expected: return 1.0
    g = [norm(x) for x in got]
    hit = 0
    for e in expected:
        ne = norm(e)
        if not ne: hit += 1; continue
        if any(ne == x or ne in x or (x and x in ne and len(x) > 0.6 * len(ne)) or difflib.SequenceMatcher(None, ne, x).ratio() > 0.85 for x in g):
            hit += 1
    return hit / len(expected)

def words_recall(expected, got, page_words=None):
    """Welk deel van de woorden uit de verwachte bereiding staat in onze bereiding? (en niet 3x te veel tekst)"""
    alle = [w for w in norm(" ".join(expected)).split() if page_words is None or w in page_words]
    ew = [w for w in alle if not w.isdigit()]  # stapnummers tellen niet mee
    gw = norm(" ".join(got)).split()
    if not ew: return 1.0
    if not gw or len(gw) > 3 * len(alle) + 50: return 0.0
    gs = set(gw)
    return sum(1 for w in ew if w in gs) / len(ew)

sites = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
random.Random(seed).shuffle(sites)


def met_verwachting(site):
    return [p for p in sorted(glob.glob(os.path.join(root, site, "*.testhtml")))
            if os.path.exists(p[: -len(".testhtml")] + ".json")]


if alle_paginas:
    # Lagen: eerst de eerste pagina van elke site, dan de tweede, enz. Rondes vullen in die volgorde,
    # met per ronde elke site hoogstens één keer.
    per_site = {s: met_verwachting(s) for s in sites}
    rij = [(s, per_site[s][laag]) for laag in range(max(map(len, per_site.values()), default=0))
           for s in sites if len(per_site[s]) > laag]
    rondes, wacht = [], []
    while rij or wacht:
        huidig, gezien, rest = [], set(), []
        for s, p in wacht + rij:
            if len(huidig) < n and s not in gezien:
                huidig.append((s, p))
                gezien.add(s)
            else:
                rest.append((s, p))
        rondes.append(huidig)
        wacht, rij = [], rest
        if not huidig:
            break
    selectie = rondes[ronde - 1] if ronde <= len(rondes) else []
    print(f"{sum(map(len, per_site.values()))} pagina's van {len(sites)} sites: {len(rondes)} rondes van hoogstens {n}")
else:
    selectie, skip = [], (ronde - 1) * n
    for site in sites:
        if len(selectie) >= n: break
        pages = met_verwachting(site)
        if not pages: continue
        if skip:
            skip -= 1
            continue
        selectie.append((site, pages[0]))

rows, lines_out = [], []
for site, page in selectie:
    exp_path = page[: -len(".testhtml")] + ".json"
    exp = json.load(open(exp_path, encoding="utf-8"))
    html = open(page, encoding="utf-8", errors="replace").read()
    url = exp.get("canonical_url") or f"https://{site}/"
    t0 = time.perf_counter()
    try:
        r, _, _ = extract_recipe(html, url)
        err = ""
    except Exception as e:  # noqa: BLE001
        r, err = None, f"{type(e).__name__}: {e}"
    ms = (time.perf_counter() - t0) * 1000
    # Ongeldig testgeval: de verwachting zelf heeft geen ingrediënten (bijv. een fotopagina zonder recept)
    ongeldig = not isinstance(exp.get("ingredients"), list) or not exp.get("ingredients")
    exp_ing = list(dict.fromkeys(exp.get("ingredients") or [])) if not ongeldig else []  # dubbele regels één keer
    exp_steps = exp.get("instructions_list") or [x for x in (exp.get("instructions") or "").split("\n") if x.strip()]
    page_words = set(norm(re.sub(r"<[^>]+>", " ", __import__("html").unescape(html))).split())
    if r:
        got_ing = [i for g in r["ingredient_groups"] for i in g["items"]]
        got_steps = [x for g in r["instruction_groups"] for x in ([g["name"]] if g.get("name") else []) + g["steps"]]  # kopjes tellen mee
        title_ok = difflib.SequenceMatcher(None, norm(exp.get("title")), norm(r["title"])).ratio() > 0.8 or norm(exp.get("title")) in norm(r["title"]) or norm(r["title"]) in norm(exp.get("title"))
        # Ingrediënten: zelfde inhoud (woorden) en ongeveer hetzelfde aantal; notatie mag verschillen.
        ew = [w for w in norm(" ".join(exp_ing)).split() if len(w) >= 3 and not w.isdigit() and w in page_words]
        gs = set(norm(" ".join(got_ing)).split())
        ing = (sum(1 for w in ew if w in gs) / len(ew)) if ew else 1.0
        if exp_ing and not (0.6 <= len(got_ing) / len(exp_ing) <= 1.7):
            ing = min(ing, 0.5)
        # Stappen: vergelijk op de hele tekst (sites splitsen stappen verschillend)
        st = words_recall(exp_steps, got_steps, page_words)
        lines_out.extend(got_ing)
    else:
        got_ing, got_steps, title_ok, ing, st = [], [], False, 0.0, 0.0
    # Kapotte testgevallen: staat de verwachte tekst wel op de opgeslagen pagina?
    def on_page(lines):
        w = [x for x in norm(" ".join(lines)).split() if len(x) >= 5]  # inhoudswoorden
        return not w or sum(1 for x in w if x in page_words) / len(w) >= 0.5
    steps_missing = bool(exp_steps) and not on_page(exp_steps)
    ing_missing = bool(exp_ing) and not on_page(exp_ing)
    note = ("stappen niet in de HTML " if steps_missing else "") + ("ingrediënten niet in de HTML" if ing_missing else "")
    ok = bool(r) and title_ok and (ing >= 0.8 or ing_missing) and (st >= 0.6 or not exp_steps or steps_missing)
    rows.append(dict(site=site, page=os.path.basename(page), ongeldig=ongeldig, lang=exp.get("language") or "?", method=(r or {}).get("method", "-"), ok=ok, title_ok=title_ok,
                     ing=round(ing, 2), steps=round(st, 2), n_exp=len(exp_ing), n_got=len(got_ing), ms=round(ms), err=err + (" [" + note.strip() + "]" if note else ""),
                     title=(r or {}).get("title", ""), image=bool((r or {}).get("image"))))

ongeldige = [r for r in rows if r["ongeldig"]]
rows = [r for r in rows if not r["ongeldig"]]
_bp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "beoordeling.json")
beoordeling = json.load(open(_bp, encoding="utf-8")) if os.path.exists(_bp) else {}
testfouten = [r for r in rows if not r["ok"] and r["page"][: -len(".testhtml")] in beoordeling]
okc = sum(r["ok"] for r in rows)
print(f"\n{okc}/{len(rows)} recepten goed uitgelezen" + (f" ({len(ongeldige)} ongeldig testgeval niet meegeteld: "
      + ", ".join(r["page"] for r in ongeldige) + ")" if ongeldige else ""))
if testfouten:
    print(f"Waarvan {len(testfouten)} afwijking door een fout in de verwachting (beoordeling.json): "
          + ", ".join(r["page"] for r in testfouten) + f"  =>  echte fouten: {len(rows) - okc - len(testfouten)}")
print()
langs = {}
for r in rows: langs.setdefault((r["lang"] or "?").split("-")[0], []).append(r["ok"])
print("Per taal:", ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(langs.items(), key=lambda x: -len(x[1]))))
meth = {}
for r in rows: meth[r["method"]] = meth.get(r["method"], 0) + 1
print("Methode:", meth)
print(f"Gemiddeld {sum(r['ms'] for r in rows)/len(rows):.0f} ms per pagina, met foto: {sum(r['image'] for r in rows)}/{len(rows)}")
print("\nNiet (helemaal) goed:")
for r in rows:
    if not r["ok"]:
        print(("  [testfout] " if r in testfouten else "  ") + f"{r['page']:<34} {r['lang']:<6} {r['method']:<10} titel={'ja' if r['title_ok'] else 'NEE'} ingr={r['ing']} ({r['n_got']}/{r['n_exp']}) stappen={r['steps']} {r['err']}")
json.dump(rows, open("/tmp/corpus_rows.json", "w"), indent=1)
json.dump(lines_out, open("/tmp/corpus_ingredients.json", "w"), ensure_ascii=False)
