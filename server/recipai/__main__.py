"""Opdrachtregel van RecipAI.

  python3 -m recipai serveer  --db pad.db [--adres 127.0.0.1] [--poort 8800] [--web ../web] [--registratie open|dicht]
  python3 -m recipai backup   --db pad.db --map /var/backups/recipai [--bewaar 14]
  python3 -m recipai gebruikers --db pad.db
  python3 -m recipai wachtwoord --db pad.db --email iemand@voorbeeld.nl
  python3 -m recipai verwijder-gebruiker --db pad.db --email iemand@voorbeeld.nl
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

    a = p.parse_args(argv)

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


if __name__ == "__main__":
    sys.exit(main())
