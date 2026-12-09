"""Een live testcorpus bouwen: echte receptpagina's van honderden sites, met een referentie-uitkomst.

Draait in GitHub Actions (zie .github/workflows/lab-corpus.yml), want daar is gewoon internet.

  python lab/corpus.py --per-site 4 --seed 1 --minuten 45 --bekend /tmp/rs/tests/test_data --uit corpus

Per site:
  1. via robots.txt en sitemaps willekeurige receptpagina's zoeken (niet de pagina's die al in de tests van
     recipe-scrapers zitten);
  2. de pagina ophalen;
  3. de referentie-uitkomst maken met recipe-scrapers (die per site een eigen, met de hand gemaakte lezer heeft);
  4. dezelfde pagina ook live door RecipAI laten ophalen en uitlezen, om te zien of het ophalen werkt.
Uitvoer in hetzelfde formaat als de testdata van recipe-scrapers: <site>/<naam>.testhtml + <naam>.json.
"""

import argparse
import concurrent.futures as cf
import glob
import gzip
import json
import os
import random
import re
import sys
import threading
import time
from urllib.parse import urlsplit

import requests
from recipe_scrapers import SCRAPERS, scrape_html

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.8,de;q=0.6,fr;q=0.5",
}
RECEPT_WOORD = re.compile(r"recept|recipe|rezept|recette|ricett|receta|receita|przepis|opskrift|oppskrift|resepti|recepty|recepten|receitas", re.I)
GEEN_RECEPT = re.compile(r"/(?:tag|tags|category|categorie|categories|kategorie|author|auteur|page|about|contact|privacy|search|zoeken|"
                         r"wp-content|wp-json|feed|shop|product|winkel|cart|account|login|video|videos|collection|collections|"
                         r"cookbook|newsletter|events?|press|jobs|faq)(?:/|$)", re.I)
PRINT_LOCK = threading.Lock()


def log(*a):
    with PRINT_LOCK:
        print(*a, flush=True)


def get(sess, url, timeout=20):
    return sess.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)


def xml_text(resp):
    data = resp.content
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except OSError:
            return ""
    return data.decode("utf-8", "replace")


def known_urls(bekend_dir):
    per_host, alle = {}, set()
    for f in glob.glob(os.path.join(bekend_dir, "*", "*.json")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except ValueError:
            continue
        u = d.get("canonical_url") or ""
        if u:
            alle.add(u.rstrip("/"))
            host = os.path.basename(os.path.dirname(f))
            per_host.setdefault(host, []).append(u)
    return per_host, alle


def path_parts(u):
    return [p for p in urlsplit(u).path.split("/") if p]


def make_filter(voorbeelden):
    """Welke adressen lijken op de bekende receptadressen van deze site?"""
    shapes = set()
    for u in voorbeelden:
        parts = path_parts(u)
        if parts:
            shapes.add((len(parts), parts[0] if len(parts) > 1 else None))

    def ok(u):
        if GEEN_RECEPT.search(urlsplit(u).path):
            return False
        parts = path_parts(u)
        if not parts:
            return False
        if shapes:
            for depth, first in shapes:
                if abs(len(parts) - depth) <= 1 and (first is None or parts[0] == first):
                    if first is None and len(parts) == 1 and parts[0].count("-") < 2:
                        continue
                    return True
            return False
        return bool(RECEPT_WOORD.search(u)) or (len(parts) == 1 and parts[0].count("-") >= 2)
    return ok


def discover(sess, host, voorbeelden, rng, deadline):
    roots = []
    try:
        r = get(sess, f"https://{host}/robots.txt", timeout=10)
        if r.ok:
            roots = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r.text)
    except requests.RequestException:
        pass
    if not roots:
        roots = [f"https://{host}/sitemap_index.xml", f"https://{host}/sitemap.xml", f"https://{host}/wp-sitemap.xml"]
    seen, urls = set(), []
    queue = list(dict.fromkeys(roots))
    ok = make_filter(voorbeelden)
    fetched = 0
    while queue and fetched < 25 and time.time() < deadline and len(urls) < 4000:
        # Sitemaps met "recipe"/"recept"/"post" in de naam eerst
        queue.sort(key=lambda u: (0 if RECEPT_WOORD.search(u) else 1 if re.search(r"post|article|artikel", u) else 2, rng.random()))
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            r = get(sess, sm, timeout=20)
        except requests.RequestException:
            continue
        fetched += 1
        if not r.ok:
            continue
        txt = xml_text(r)
        locs = [x.strip() for x in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</loc>", txt, re.S)]
        if "<sitemapindex" in txt:
            queue.extend(locs)
        else:
            urls.extend(u for u in locs if ok(u))
    return list(dict.fromkeys(urls))


def reference(html, url, host, wild):
    s = scrape_html(html, org_url=url, supported_only=not wild)

    def f(name):
        try:
            return getattr(s, name)()
        except Exception:  # noqa: BLE001
            return None

    groups = f("ingredient_groups")
    if groups:
        groups = [{"ingredients": list(g.ingredients), "purpose": g.purpose} for g in groups]
    return {
        "title": f("title"), "ingredients": f("ingredients"), "ingredient_groups": groups,
        "instructions_list": f("instructions_list"), "canonical_url": f("canonical_url") or url, "language": f("language"),
        "site_name": f("site_name"), "host": host, "yields": f("yields"), "image": f("image"), "wild": wild, "url": url,
    }


def recipai_live(url):
    """Haal dezelfde pagina op zoals RecipAI dat op de server doet, en lees hem uit."""
    from recipai.extract import extract_recipe
    from recipai.fetch import FetchError, fetch_html
    try:
        final, text = fetch_html(url)
    except FetchError as e:
        return {"ok": False, "fout": e.code, "detail": e.detail[:120]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "fout": "crash", "detail": repr(e)[:200]}
    try:
        r, _, _ = extract_recipe(text, final)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "fout": "extract_crash", "detail": repr(e)[:200]}
    if not r:
        return {"ok": False, "fout": "no_recipe"}
    return {"ok": True, "methode": r.get("method"), "ingr": sum(len(g["items"]) for g in r["ingredient_groups"]),
            "stappen": sum(len(g["steps"]) for g in r["instruction_groups"])}


def do_host(host, voorbeelden, alle_bekend, args, wild, deadline_global):
    rng = random.Random(f"{args.seed}-{host}")
    sess = requests.Session()
    stats = {"host": host, "wild": wild, "sitemap_urls": 0, "geprobeerd": 0, "gelukt": 0, "codes": {}, "recipai": None}
    deadline = min(deadline_global, time.time() + args.per_host_sec)
    try:
        cands = discover(sess, host, voorbeelden, rng, deadline)
    except Exception as e:  # noqa: BLE001
        stats["fout"] = repr(e)[:200]
        return stats
    cands = [u for u in cands if u.rstrip("/") not in alle_bekend]
    stats["sitemap_urls"] = len(cands)
    rng.shuffle(cands)
    n = 0
    for url in cands[: args.per_site * 5]:
        if n >= args.per_site or time.time() > deadline:
            break
        stats["geprobeerd"] += 1
        try:
            r = get(sess, url)
        except requests.RequestException as e:
            stats["codes"]["err"] = stats["codes"].get("err", 0) + 1
            continue
        stats["codes"][str(r.status_code)] = stats["codes"].get(str(r.status_code), 0) + 1
        if r.status_code != 200 or "html" not in r.headers.get("Content-Type", "html") or len(r.text) < 3000:
            time.sleep(1)
            continue
        html = r.text
        try:
            ref = reference(html, r.url, host, wild)
        except Exception:  # noqa: BLE001
            time.sleep(1)
            continue
        if not ref["title"] or not ref["ingredients"] or len(ref["ingredients"]) < 2 or not ref["instructions_list"]:
            time.sleep(1)
            continue
        n += 1
        d = os.path.join(args.uit, host)
        os.makedirs(d, exist_ok=True)
        naam = f"{re.sub(r'[^a-z0-9]+', '_', host)}_{args.seed}_{n}"
        open(os.path.join(d, naam + ".testhtml"), "w", encoding="utf-8").write(html)
        json.dump(ref, open(os.path.join(d, naam + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if stats["recipai"] is None:
            stats["recipai"] = {"url": r.url, **recipai_live(r.url)}
        time.sleep(1)
    stats["gelukt"] = n
    log(f"{host:<35} {'wild' if wild else '    '} sitemap={stats['sitemap_urls']:<5} gelukt={n} codes={stats['codes']} "
        f"recipai={(stats['recipai'] or {}).get('ok')}")
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-site", type=int, default=4)
    ap.add_argument("--seed", default="1")
    ap.add_argument("--minuten", type=float, default=45)
    ap.add_argument("--per-host-sec", type=float, default=240)
    ap.add_argument("--bekend", required=True)
    ap.add_argument("--extra", default=os.path.join(os.path.dirname(__file__), "extra_sites.txt"))
    ap.add_argument("--uit", default="corpus")
    ap.add_argument("--threads", type=int, default=32)
    args = ap.parse_args()

    per_host, alle = known_urls(args.bekend)
    hosts = sorted(SCRAPERS.keys())
    extra = []
    if os.path.exists(args.extra):
        extra = [ln.strip() for ln in open(args.extra, encoding="utf-8") if ln.strip() and not ln.startswith("#")]
    jobs = [(h, False) for h in hosts] + [(h, True) for h in extra if h not in SCRAPERS]
    random.Random(args.seed).shuffle(jobs)
    log(f"{len(hosts)} sites met eigen lezer in recipe-scrapers, {len(jobs) - len(hosts)} extra sites; {len(alle)} bekende pagina's overgeslagen")

    deadline = time.time() + args.minuten * 60
    os.makedirs(args.uit, exist_ok=True)
    rapport = []
    with cf.ThreadPoolExecutor(args.threads) as ex:
        futs = [ex.submit(do_host, h, per_host.get(h, []) or per_host.get(h.replace("www.", ""), []), alle, args, wild, deadline)
                for h, wild in jobs]
        for fut in cf.as_completed(futs):
            try:
                rapport.append(fut.result())
            except Exception as e:  # noqa: BLE001
                log("CRASH", repr(e))
    json.dump(rapport, open(os.path.join(args.uit, "rapport.json"), "w"), indent=1)
    pages = sum(s["gelukt"] for s in rapport)
    sites = sum(1 for s in rapport if s["gelukt"])
    live = [s["recipai"] for s in rapport if s.get("recipai")]
    ok = sum(1 for x in live if x["ok"])
    log(f"\nKLAAR: {pages} pagina's van {sites} sites. RecipAI live: {ok}/{len(live)} goed opgehaald en uitgelezen.")
    fouten = {}
    for x in live:
        if not x["ok"]:
            fouten[x["fout"]] = fouten.get(x["fout"], 0) + 1
    log("RecipAI live fouten:", fouten)


if __name__ == "__main__":
    main()
