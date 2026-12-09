"""Opdrachtregel van RecipAI.

  python3 -m recipai serveer  --db pad.db [--adres 127.0.0.1] [--poort 8800] [--web ../web] [--registratie open|dicht]
  python3 -m recipai backup   --db pad.db --map /var/backups/recipai [--bewaar 14]
  python3 -m recipai gebruikers --db pad.db
  python3 -m recipai wachtwoord --db pad.db --email iemand@voorbeeld.nl
  python3 -m recipai verwijder-gebruiker --db pad.db --email iemand@voorbeeld.nl
  python3 -m recipai modellen [--haal kern|alles|NAAM ...]   vertaalmodellen tonen of ophalen
  python3 -m recipai vertaal [--van fr] [--naar nl] "tekst"   de eigen vertaler proberen
"""

import argparse
import glob
import os
import secrets
import sys
import time

from .db import DB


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

    a = p.parse_args(argv)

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


def _vertaal(a):
    from . import translate as T
    from . import vertaler as V
    tekst = " ".join(a.tekst)
    bron = a.van or T.detect_lang({"title": "", "ingredient_groups": [], "instruction_groups": [{"steps": [tekst]}]}) or "mul"
    t0 = time.time()
    uit = V.VERTALER.vertaal([(a.soort, tekst)], bron, a.naar)[0]
    print(uit)
    print(f"({bron} -> {a.naar}, {time.time() - t0:.1f} s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
