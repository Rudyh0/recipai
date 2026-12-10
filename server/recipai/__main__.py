"""Opdrachtregel van RecipAI.

  python3 -m recipai serveer  --db pad.db [--adres 127.0.0.1] [--poort 8800] [--web ../web] [--registratie open|dicht]
  python3 -m recipai backup   --db pad.db --map /var/backups/recipai [--bewaar 14]
  python3 -m recipai gebruikers --db pad.db
  python3 -m recipai wachtwoord --db pad.db --email iemand@voorbeeld.nl
  python3 -m recipai verwijder-gebruiker --db pad.db --email iemand@voorbeeld.nl
  python3 -m recipai modellen [--haal kern|alles|NAAM ...]   vertaalmodellen tonen of ophalen
  python3 -m recipai vertaal [--van fr] [--naar nl] "tekst"   de eigen vertaler proberen
  python3 -m recipai browserhulp --poort 8821                  headless Chromium voor lastige sites (eigen dienst)
  python3 -m recipai lees https://...                          een receptpagina uitlezen zoals de app dat doet
  python3 -m recipai taalmodel [--kies] [--haal NAAM --map DIR] het taalmodel van de beste vertaler kiezen of ophalen
"""

import argparse
import glob
import json
import os
import secrets
import sys
import time

from .db import DB


def _bestand(a):
    """Foto's of een document lezen zoals de app, of (--test) controleren dat het lezen van foto's werkt."""
    from . import bestanden, ocr
    if a.test:
        if not ocr.beschikbaar():
            print("Foto's lezen: niet beschikbaar (rapidocr, onnxruntime of opencv ontbreekt).")
            return 1
        from PIL import Image, ImageDraw, ImageFont
        import io
        img = Image.new("RGB", (1400, 700), "white")
        d = ImageDraw.Draw(img)
        try:
            f = ImageFont.load_default(size=44)
        except TypeError:  # Pillow ouder dan 10.1
            print("Foto's lezen: Pillow is te oud voor de zelftest (maar het lezen zelf kan wel werken).")
            return 0
        regels = ["Pannenkoeken", "Ingredienten", "250 g bloem", "500 ml melk", "2 eieren", "Bereiding",
                  "Meng de bloem met de melk en de eieren."]
        for i, t in enumerate(regels):
            d.text((60, 30 + i * 90), t, fill="black", font=f)
        b = io.BytesIO()
        img.save(b, "PNG")
        t0 = time.time()
        recept, _onzeker, _info = bestanden.lees([("test.png", b.getvalue())])
        items = [x for g in recept["ingredient_groups"] for x in g["items"]]
        goed = recept["title"] == "Pannenkoeken" and items == ["250 g bloem", "500 ml melk", "2 eieren"]
        print(f"Foto's lezen: {'werkt' if goed else 'leest iets anders dan verwacht'} ({time.time() - t0:.1f} s)")
        if not goed:
            print(json.dumps(recept, ensure_ascii=False, indent=1))
        return 0 if goed else 1
    if not a.paden:
        print("Geef een of meer bestanden op (of --test).")
        return 2
    bestandjes = [(os.path.basename(p), open(p, "rb").read()) for p in a.paden]
    t0 = time.time()
    try:
        recept, onzeker, info = bestanden.lees(bestandjes, lambda stap, **kw: print(f"  {stap} {kw.get('pagina', '')}".rstrip()))
    except (bestanden.BestandFout, ocr.OcrFout) as e:
        print(f"Niet gelukt: {e.code}")
        return 1
    print(f"\n{recept['title']}  ({info.get('soort')}, {time.time() - t0:.1f} s)")
    for k in ("servings", "prep_min", "cook_min", "total_min"):
        if recept.get(k):
            print(f"  {k}: {recept[k]}")
    for g in recept["ingredient_groups"]:
        if g["name"]:
            print(f"\n  [{g['name']}]")
        for x in g["items"]:
            print(f"  - {x}")
    for g in recept["instruction_groups"]:
        if g["name"]:
            print(f"\n  [{g['name']}]")
        for i, x in enumerate(g["steps"], 1):
            print(f"  {i}. {x}")
    if onzeker:
        print(f"\nTwijfel ({len(onzeker)}): " + "; ".join(", ".join(o["woorden"]) or o["waar"] for o in onzeker))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="recipai", description="RecipAI-server")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serveer", aliases=["serve"], help="start de server")
    s.add_argument("--db", required=True)
    s.add_argument("--adres", "--host", default="127.0.0.1")
    s.add_argument("--poort", "--port", type=int, default=8800)
    s.add_argument("--web", help="map met de website (alleen voor lokaal testen; op de server doet nginx dit)")
    s.add_argument("--registratie", choices=["open", "dicht"], default=os.environ.get("RECIPAI_REGISTRATIE", "open"))

    b = sub.add_parser("backup", help="maak een back-up van de database")
    b.add_argument("--db", required=True)
    b.add_argument("--map", required=True)
    b.add_argument("--bewaar", type=int, default=14, help="aantal dagen")

    g = sub.add_parser("gebruikers", aliases=["users"], help="toon alle accounts")
    g.add_argument("--db", required=True)

    w = sub.add_parser("wachtwoord", aliases=["reset-password"], help="geef een account een nieuw wachtwoord")
    w.add_argument("--db", required=True)
    w.add_argument("--email", required=True)

    v = sub.add_parser("verwijder-gebruiker", aliases=["delete-user"], help="verwijder een account en zijn recepten")
    v.add_argument("--db", required=True)
    v.add_argument("--email", required=True)

    m = sub.add_parser("modellen", aliases=["models"], help="vertaalmodellen tonen of ophalen")
    m.add_argument("--haal", nargs="+", metavar="NAAM", help="kern (de basis), alles, of namen van modellen")
    m.add_argument("--snel", action="store_true", help="bij 'kern': zonder het grote model (minder geheugen)")

    t = sub.add_parser("vertaal", aliases=["translate"], help="de eigen vertaler proberen")
    t.add_argument("tekst", nargs="+")
    t.add_argument("--van", default="", help="taal van de tekst (leeg = raden)")
    t.add_argument("--naar", default="nl")
    t.add_argument("--soort", default="stap", choices=["stap", "ingr", "titel", "kop", "tekst"])
    t.add_argument("--beste", action="store_true", help="met het taalmodel (de beste laag) in plaats van de snelle vertaler")

    bh = sub.add_parser("browserhulp", help="headless Chromium voor sites die een gewone aanvraag weigeren")
    bh.add_argument("--poort", type=int, default=8821)

    le = sub.add_parser("lees", help="een receptpagina uitlezen zoals de app (zo nodig via de browserhulp)")
    le.add_argument("url")
    le.add_argument("--archief", action="store_true", help="meteen de kopie uit het Internet Archive proberen")

    bs = sub.add_parser("bestand", help="een recept uit foto's, PDF of Word lezen, zoals de app (of --test)")
    bs.add_argument("paden", nargs="*", help="foto's of één document")
    bs.add_argument("--test", action="store_true", help="controleer dat het lezen van foto's werkt")

    tm = sub.add_parser("taalmodel", help="het taalmodel van de beste vertaler kiezen of ophalen (llama.cpp)")
    tm.add_argument("--kies", action="store_true", help="welk model past op deze machine (of 'geen')")
    tm.add_argument("--geheugen", type=int, help="geheugen in MB (standaard: van deze machine)")
    tm.add_argument("--map", default="/opt/recipai/taalmodel", help="map voor llama-server en het model")
    tm.add_argument("--haal", metavar="NAAM", help="llama-server en dit model ophalen en controleren")

    a = p.parse_args(argv)

    if a.cmd == "lees":
        return _lees(a)
    if a.cmd == "bestand":
        return _bestand(a)
    if a.cmd == "taalmodel":
        return _taalmodel(a)
    if a.cmd == "browserhulp":
        from .browserhulp import serveer
        return serveer(a.poort)

    if a.cmd in ("modellen", "models"):
        return _modellen(a)
    if a.cmd in ("vertaal", "translate"):
        return _vertaal(a)

    if a.cmd in ("serveer", "serve"):
        from .web import serve
        serve(a.db, a.adres, a.poort, a.web, registration=a.registratie == "open")
        return 0

    db = DB(a.db)
    if a.cmd == "backup":
        os.makedirs(a.map, exist_ok=True)
        doel = os.path.join(a.map, time.strftime("recipai-%Y%m%d-%H%M%S.db"))
        db.backup(doel)
        grens = time.time() - a.bewaar * 86400
        for f in glob.glob(os.path.join(a.map, "recipai-*.db")):
            if os.path.getmtime(f) < grens:
                os.remove(f)
        print(f"Back-up: {doel}")
        return 0
    if a.cmd in ("gebruikers", "users"):
        rows = db.list_users()
        if not rows:
            print("Nog geen accounts.")
        for r in rows:
            print(f"{r['id']:>4}  {r['email']:<40} {r['name']:<24} {r['recipes']:>5} recepten  sinds {time.strftime('%d-%m-%Y', time.localtime(r['created']))}")
        return 0
    u = db.user_by_email(a.email)
    if not u:
        print(f"Geen account met e-mailadres {a.email}.", file=sys.stderr)
        return 1
    if a.cmd in ("wachtwoord", "reset-password"):
        pw = secrets.token_urlsafe(9)
        db.set_password(u["id"], pw)
        print(f"Nieuw wachtwoord voor {u['email']}: {pw}")
        print("Alle sessies van dit account zijn uitgelogd. Laat de gebruiker het wachtwoord daarna zelf wijzigen.")
        return 0
    if a.cmd in ("verwijder-gebruiker", "delete-user"):
        db.delete_user(u["id"])
        print(f"Account {u['email']} en zijn recepten zijn verwijderd.")
        return 0
    return 1


def _taalmodel(a):
    from . import taalmodel as TM
    man = TM.manifest()
    if a.kies:
        geheugen = a.geheugen
        if geheugen is None:
            try:
                with open("/proc/meminfo", encoding="ascii") as f:
                    geheugen = next(int(x.split()[1]) // 1024 for x in f if x.startswith("MemTotal:"))
            except (OSError, StopIteration, ValueError):
                geheugen = 0
        os.makedirs(a.map, exist_ok=True)
        import shutil
        schijf = shutil.disk_usage(a.map).free // 1_000_000
        for m in man.get("modellen", []):  # wat er al staat, telt mee als vrije ruimte
            pad = TM.model_pad(a.map, m["naam"])
            if os.path.exists(pad):
                schijf += os.path.getsize(pad) // 1_000_000
        print(TM.kies(geheugen, os.cpu_count() or 1, schijf, man) or "geen")
        return 0
    if a.haal:
        try:
            TM.haal_server(a.map, man)
            pad = TM.haal_model(a.haal, a.map, man)
        except TM.TaalmodelFout as e:
            print(f"Mislukt: {e}", file=sys.stderr)
            return 1
        print(f"Klaar: {pad}")
        return 0
    print(f"llama.cpp {man.get('llama_cpp', '')} ({', '.join(man.get('server', {}))}), release {man.get('release', '')}")
    for m in man.get("modellen", []):
        staat = "aanwezig" if TM.model_klaar(a.map, m) else "niet opgehaald"
        print(f"  {m['naam']:<16} {m['grootte'] / 1e9:4.1f} GB  vanaf {m['min_geheugen_mb'] / 1000:.0f} GB geheugen"
              f" en {m.get('min_kernen', 1)} kernen  ({staat})  {m.get('licentie', '')}")
    return 0


def _modellen(a):
    from . import vertaler as V
    if a.haal:
        namen = []
        for n in a.haal:
            if n == "kern":
                namen += [x for x in V.KERN if not (a.snel and x in V.ALLEEN_HOOG)]
            elif n == "alles":
                namen += [x["naam"] for x in (V._manifest() or {}).get("modellen", []) if x["naam"] not in V.KAPOT]
            else:
                namen.append(n)
        fouten = 0
        for n in dict.fromkeys(namen):
            if os.path.isfile(os.path.join(V.model_map(), n, "model.bin")):
                print(f"  {n:<16} al aanwezig")
                continue
            t0 = time.time()
            try:
                V.download_model(n)
                print(f"  {n:<16} opgehaald ({time.time() - t0:.0f} s)")
            except Exception as e:  # noqa: BLE001
                fouten += 1
                print(f"  {n:<16} MISLUKT: {e}", file=sys.stderr)
        return 1 if fouten else 0
    V.VERTALER.scan(force=True)
    print(f"Map: {V.model_map()}")
    print(f"Vertaler: {'klaar' if V.VERTALER.runtime_ok() else 'ctranslate2/sentencepiece ontbreken'}"
          f", kwaliteit {V.kwaliteit()}")
    lokaal = sorted(V.VERTALER.modellen)
    print(f"Aanwezig ({len(lokaal)}): {' '.join(lokaal) or '-'}")
    man = V._manifest() or {}
    rest = [x["naam"] for x in man.get("modellen", []) if x["naam"] not in lokaal and x["naam"] not in V.KAPOT]
    if rest:
        print(f"Wordt opgehaald zodra nodig ({len(rest)}): {' '.join(rest)}")
    return 0


def _lees(a):
    from . import archief, browserhulp
    from .extract import extract_recipe
    from .fetch import FetchError, fetch_html, normalise_url
    try:
        url = normalise_url(a.url)
    except FetchError as e:
        print(f"Ongeldig adres: {e.code}", file=sys.stderr)
        return 2
    r, hoe = None, "gewone aanvraag"
    t0 = time.time()
    if not a.archief:
        try:
            final, html = fetch_html(url)
            r = extract_recipe(html, final)[0]
            if r is None:
                print("Gewone aanvraag: pagina opgehaald, maar geen recept gevonden")
        except FetchError as e:
            print(f"Gewone aanvraag: {e.code} {getattr(e, 'detail', '') or ''}".rstrip())
    if r is None and not a.archief and browserhulp.beschikbaar():
        print("Nu met de browserhulp (headless Chromium)...")
        try:
            final, html = browserhulp.open_pagina(url)
            r, hoe = extract_recipe(html, final)[0], "browserhulp"
        except FetchError as e:
            print(f"Browserhulp: {e.code}")
    if r is None and archief.aan():
        print("Nu een bewaarde kopie uit het Internet Archive...")
        try:
            html, ts, waar = archief.haal(url, deadline=time.time() + 60,
                                          controle=lambda h: extract_recipe(h, url)[0] is not None)
            r, hoe = extract_recipe(html, url)[0], f"het Internet Archive (versie van {archief.datum(ts)}, {waar})"
        except FetchError as e:
            print(f"Archief: {e.code}" + (f" ({'; '.join(archief.haal.fouten)})" if archief.haal.fouten else ""))
            if e.code == "archief_druk":
                minuten = max(1, -(-archief.wachttijd() // 60))
                print("Het archief houdt deze server even tegen (te veel aanvragen vanaf dit serveradres). RecipAI laat het")
                print(f"nu {minuten} minuten met rust; probeer het daarna nog eens. Of open de kopie in je eigen browser en")
                print(f"stuur hem door: {e.detail}")
    if r is None:
        print("Geen recept gevonden.")
        return 1
    n_i = sum(len(g["items"]) for g in r["ingredient_groups"])
    n_s = sum(len(g["steps"]) for g in r["instruction_groups"])
    print(f"Gelukt via {hoe} in {time.time() - t0:.1f} s: {r['title']!r}, {n_i} ingrediënten, {n_s} stappen ({r.get('method')})")
    return 0


def _vertaal(a):
    from . import translate as T
    from . import vertaler as V
    tekst = " ".join(a.tekst)
    bron = a.van or T.detect_lang({"title": "", "ingredient_groups": [], "instruction_groups": [{"steps": [tekst]}]}) or "mul"
    t0 = time.time()
    if a.beste:
        from . import taalmodel as TM
        if not TM.beschikbaar():
            print("Het taalmodel staat niet aan (RECIPAI_TAALMODEL_URL ontbreekt).", file=sys.stderr)
            return 1
        try:
            uit = TM.vertaal([(a.soort, tekst)], bron, a.naar)[0]
        except TM.TaalmodelFout as e:
            print(f"Mislukt: {e}", file=sys.stderr)
            return 1
        if uit is None:
            print("(het taalmodel gaf geen bruikbare vertaling; de app gebruikt dan de snelle vertaler)", file=sys.stderr)
            uit = V.VERTALER.vertaal([(a.soort, tekst)], bron, a.naar)[0]
    else:
        uit = V.VERTALER.vertaal([(a.soort, tekst)], bron, a.naar)[0]
    print(uit)
    print(f"({bron} -> {a.naar}, {time.time() - t0:.1f} s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
