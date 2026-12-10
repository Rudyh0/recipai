"""Opslag in SQLite (één bestand, standaard /var/lib/recipai/recipai.db)."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id        INTEGER PRIMARY KEY,
    email     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name      TEXT NOT NULL DEFAULT '',
    pw_hash   TEXT NOT NULL,
    lang      TEXT NOT NULL DEFAULT 'nl',
    units     TEXT NOT NULL DEFAULT 'metric',
    theme     TEXT NOT NULL DEFAULT 'system',
    created   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created    INTEGER NOT NULL,
    expires    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS folders (
    id       TEXT PRIMARY KEY,
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name     TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS folders_user ON folders(user_id);
CREATE TABLE IF NOT EXISTS recipes (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    folder_id   TEXT REFERENCES folders(id) ON DELETE SET NULL,
    title       TEXT NOT NULL,
    image       TEXT NOT NULL DEFAULT '',
    source_url  TEXT NOT NULL DEFAULT '',
    data        TEXT NOT NULL,
    share_token TEXT UNIQUE,
    created     INTEGER NOT NULL,
    updated     INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recipes_user ON recipes(user_id, updated);
CREATE TABLE IF NOT EXISTS shares (
    token   TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS translations (
    key     TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS diners (
    id       TEXT PRIMARY KEY,
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    titel    TEXT NOT NULL,
    data     TEXT NOT NULL,
    created  INTEGER NOT NULL,
    updated  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS diners_user ON diners(user_id, updated);
CREATE TABLE IF NOT EXISTS huishoudens (
    id       TEXT PRIMARY KEY,
    naam     TEXT NOT NULL,
    eigenaar INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS huishouden_leden (
    user_id       INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    huishouden_id TEXT NOT NULL REFERENCES huishoudens(id) ON DELETE CASCADE,
    sinds         INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS huishouden_leden_hh ON huishouden_leden(huishouden_id);
CREATE TABLE IF NOT EXISTS uitnodigingen (
    id            TEXT PRIMARY KEY,
    huishouden_id TEXT NOT NULL REFERENCES huishoudens(id) ON DELETE CASCADE,
    van           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email         TEXT COLLATE NOCASE,
    token         TEXT UNIQUE,
    created       INTEGER NOT NULL,
    verloopt      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS uitnodigingen_email ON uitnodigingen(email);
CREATE TABLE IF NOT EXISTS import_cache (
    url     TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    fetched INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dobbelsteen_uit (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE
);
"""

SESSION_DAYS = 90
UITNODIGING_DAGEN = 30   # een uitnodiging op e-mailadres
LINK_DAGEN = 7           # een uitnodigingslink (iedereen met de link kan meedoen, dus korter)
MAX_LEDEN = 20
CACHE_SECONDS = 6 * 3600


def now():
    return int(time.time())


def new_id(n=8):
    return secrets.token_urlsafe(n).replace("-", "x").replace("_", "y")


class DB:
    def __init__(self, path):
        self.path = path
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    def _raw(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=15000")
        return c

    @contextmanager
    def connect(self):
        """Eén transactie: commit bij succes, rollback bij een fout, en altijd netjes sluiten."""
        c = self._raw()
        try:
            with c:
                yield c
        finally:
            c.close()

    # --------------------------------------------------------------- wachtwoorden

    @staticmethod
    def hash_password(pw):
        salt = secrets.token_bytes(16)
        dk = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
        return f"scrypt$16384$8$1${salt.hex()}${dk.hex()}"

    @staticmethod
    def check_password(pw, stored):
        try:
            _, n, r, p, salt, dk = stored.split("$")
            test = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(dk) // 2)
            return hmac.compare_digest(test.hex(), dk)
        except (ValueError, TypeError):
            return False

    DUMMY_HASH = None  # wordt bij eerste gebruik gevuld; gelijke rekentijd als het account niet bestaat

    # --------------------------------------------------------------- gebruikers

    def create_user(self, email, name, password, lang="nl", units="metric"):
        with self.connect() as c:
            cur = c.execute(
                "INSERT INTO users(email, name, pw_hash, lang, units, created) VALUES (?,?,?,?,?,?)",
                (email, name, self.hash_password(password), lang, units, now()),
            )
            return cur.lastrowid

    def user_by_email(self, email):
        with self.connect() as c:
            return c.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def user_by_id(self, uid):
        with self.connect() as c:
            return c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

    def verify_login(self, email, password):
        u = self.user_by_email(email)
        if u is None:
            if DB.DUMMY_HASH is None:
                DB.DUMMY_HASH = self.hash_password("dummy-password")
            self.check_password(password, DB.DUMMY_HASH)
            return None
        return u if self.check_password(password, u["pw_hash"]) else None

    def update_user(self, uid, **fields):
        allowed = {k: v for k, v in fields.items() if k in ("name", "lang", "units", "theme")}
        if not allowed:
            return
        sets = ", ".join(f"{k} = ?" for k in allowed)
        with self.connect() as c:
            c.execute(f"UPDATE users SET {sets} WHERE id = ?", (*allowed.values(), uid))  # noqa: S608 (vaste kolomnamen)

    def set_password(self, uid, password):
        with self.connect() as c:
            c.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (self.hash_password(password), uid))
            c.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))

    def delete_user(self, uid):
        self.verlaat_huishouden(uid)  # een ander lid wordt eigenaar; de anderen houden hun huishouden
        with self.connect() as c:
            c.execute("DELETE FROM users WHERE id = ?", (uid,))

    def list_users(self):
        with self.connect() as c:
            return c.execute(
                "SELECT u.id, u.email, u.name, u.created, (SELECT COUNT(*) FROM recipes r WHERE r.user_id = u.id) AS recipes "
                "FROM users u ORDER BY u.id"
            ).fetchall()

    # --------------------------------------------------------------- sessies

    def create_session(self, uid):
        token = secrets.token_urlsafe(32)
        th = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as c:
            c.execute("INSERT INTO sessions VALUES (?,?,?,?)", (th, uid, now(), now() + SESSION_DAYS * 86400))
            c.execute("DELETE FROM sessions WHERE expires < ?", (now(),))
        return token

    def session_user(self, token):
        if not token or len(token) > 100:
            return None
        th = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as c:
            row = c.execute(
                "SELECT u.* , s.expires FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires > ?",
                (th, now()),
            ).fetchone()
            if row and row["expires"] - now() < (SESSION_DAYS - 1) * 86400:
                # Verleng bij gebruik (hooguit één keer per dag een schrijfactie).
                c.execute("UPDATE sessions SET expires = ? WHERE token_hash = ?", (now() + SESSION_DAYS * 86400, th))
            return row

    def delete_session(self, token):
        th = hashlib.sha256((token or "").encode()).hexdigest()
        with self.connect() as c:
            c.execute("DELETE FROM sessions WHERE token_hash = ?", (th,))

    # --------------------------------------------------------------- mappen

    def folders(self, uid):
        with self.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT id, name, position, created FROM folders WHERE user_id = ? ORDER BY position, created", (uid,))]

    def create_folder(self, uid, name):
        fid = new_id(6)
        with self.connect() as c:
            pos = c.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM folders WHERE user_id = ?", (uid,)).fetchone()[0]
            c.execute("INSERT INTO folders VALUES (?,?,?,?,?)", (fid, uid, name, pos, now()))
        return {"id": fid, "name": name, "position": pos}

    def rename_folder(self, uid, fid, name):
        with self.connect() as c:
            return c.execute("UPDATE folders SET name = ? WHERE id = ? AND user_id = ?", (name, fid, uid)).rowcount > 0

    def reorder_folders(self, uid, ids):
        with self.connect() as c:
            for i, fid in enumerate(ids):
                c.execute("UPDATE folders SET position = ? WHERE id = ? AND user_id = ?", (i + 1, fid, uid))

    def delete_folder(self, uid, fid, with_recipes=False):
        with self.connect() as c:
            if with_recipes:
                c.execute("DELETE FROM recipes WHERE folder_id = ? AND user_id = ?", (fid, uid))
            return c.execute("DELETE FROM folders WHERE id = ? AND user_id = ?", (fid, uid)).rowcount > 0

    def folder_owned(self, uid, fid):
        if not fid:
            return True
        with self.connect() as c:
            return c.execute("SELECT 1 FROM folders WHERE id = ? AND user_id = ?", (fid, uid)).fetchone() is not None

    # --------------------------------------------------------------- recepten

    def library(self, uid):
        """Alle recepten (kort), met wat nodig is om te zoeken: tijd, labels en een zoektekst."""
        from . import labels
        recipes, bijwerken = [], []
        with self.connect() as c:
            for row in c.execute(
                    "SELECT id, folder_id, title, image, source_url, share_token IS NOT NULL AS shared, created, updated, data "
                    "FROM recipes WHERE user_id = ? ORDER BY updated DESC", (uid,)):
                r = dict(row)
                try:
                    data = json.loads(r.pop("data"))
                except ValueError:
                    data = {}
                if labels.verouderd(data.get("labels")):
                    labels.vul_aan(data)  # oudere recepten (of betere labels): één keer uitrekenen en bewaren
                    bijwerken.append((json.dumps(data, ensure_ascii=False), r["id"]))
                r["tijd"] = labels.tijd(data)
                r["labels"] = {k: v for k, v in data["labels"].items() if k not in ("handmatig", "v")}
                r["zoek"] = labels.zoektekst(data)
                r["porties"] = data.get("servings")
                recipes.append(r)
            if bijwerken:
                c.executemany("UPDATE recipes SET data = ? WHERE id = ?", bijwerken)
        hh = self.huishouden(uid)
        return {"folders": self.folders(uid), "recipes": recipes, "diners": self.diners(uid),
                "huishouden": {**hh, "recepten": self.huishouden_recepten(uid)} if hh else None,
                "uitnodigingen": self.uitnodigingen_voor(uid)}

    # --------------------------------------------------------------- diners

    def diners(self, uid):
        """Kort: voor de zijbalk."""
        uit = []
        with self.connect() as c:
            for row in c.execute("SELECT id, titel, data, created, updated FROM diners WHERE user_id = ? ORDER BY updated DESC",
                                 (uid,)):
                try:
                    data = json.loads(row["data"])
                except ValueError:
                    data = {}
                uit.append({"id": row["id"], "titel": row["titel"], "personen": data.get("personen"),
                            "gangen": [{"naam": g.get("naam", ""), "titel": (g.get("recept") or {}).get("title", "")}
                                       for g in data.get("gangen") or []],
                            "created": row["created"], "updated": row["updated"]})
        return uit

    def count_diners(self, uid):
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM diners WHERE user_id = ?", (uid,)).fetchone()[0]

    def save_diner(self, uid, diner):
        did = new_id(8)
        t = now()
        with self.connect() as c:
            c.execute("INSERT INTO diners (id, user_id, titel, data, created, updated) VALUES (?, ?, ?, ?, ?, ?)",
                      (did, uid, diner["titel"], json.dumps(diner, ensure_ascii=False), t, t))
        return did

    def get_diner(self, uid, did):
        """Het diner, met de nieuwste versie van recepten die in je receptenboek staan."""
        with self.connect() as c:
            row = c.execute("SELECT id, data, created, updated FROM diners WHERE id = ? AND user_id = ?", (did, uid)).fetchone()
            if not row:
                return None
            data = json.loads(row["data"])
            for g in data.get("gangen") or []:
                if g.get("recept_id"):
                    r = c.execute("SELECT data FROM recipes WHERE id = ? AND user_id = ?", (g["recept_id"], uid)).fetchone()
                    if r:
                        g["recept"] = json.loads(r["data"])
                    else:
                        g["recept_id"] = None  # intussen weggegooid: de kopie in het diner blijft
        return {"id": row["id"], "diner": data, "created": row["created"], "updated": row["updated"]}

    def update_diner(self, uid, did, diner):
        with self.connect() as c:
            cur = c.execute("UPDATE diners SET titel = ?, data = ?, updated = ? WHERE id = ? AND user_id = ?",
                            (diner["titel"], json.dumps(diner, ensure_ascii=False), now(), did, uid))
            return cur.rowcount > 0

    def delete_diner(self, uid, did):
        with self.connect() as c:
            return c.execute("DELETE FROM diners WHERE id = ? AND user_id = ?", (did, uid)).rowcount > 0

    def count_recipes(self, uid):
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM recipes WHERE user_id = ?", (uid,)).fetchone()[0]

    def save_recipe(self, uid, recipe, folder_id=None):
        rid = new_id(8)
        t = now()
        with self.connect() as c:
            c.execute(
                "INSERT INTO recipes(id, user_id, folder_id, title, image, source_url, data, created, updated) VALUES (?,?,?,?,?,?,?,?,?)",
                (rid, uid, folder_id, recipe["title"], recipe.get("image", ""), recipe.get("source_url", ""),
                 json.dumps(recipe, ensure_ascii=False), t, t),
            )
        return rid

    def get_recipe(self, uid, rid):
        with self.connect() as c:
            row = c.execute("SELECT * FROM recipes WHERE id = ? AND user_id = ?", (rid, uid)).fetchone()
        if not row:
            return None
        return {"id": row["id"], "folder_id": row["folder_id"], "share_token": row["share_token"],
                "created": row["created"], "updated": row["updated"], "recipe": json.loads(row["data"])}

    def update_recipe(self, uid, rid, recipe=None, folder_id=False, title=None):
        sets, vals = [], []
        if recipe is not None:
            sets += ["data = ?", "title = ?", "image = ?", "source_url = ?"]
            vals += [json.dumps(recipe, ensure_ascii=False), recipe["title"], recipe.get("image", ""), recipe.get("source_url", "")]
        if folder_id is not False:
            sets.append("folder_id = ?")
            vals.append(folder_id)
        with self.connect() as c:
            if title is not None and recipe is None:
                row = c.execute("SELECT data FROM recipes WHERE id = ? AND user_id = ?", (rid, uid)).fetchone()
                if not row:
                    return False
                data = json.loads(row["data"])
                data["title"] = title
                sets += ["data = ?", "title = ?"]
                vals += [json.dumps(data, ensure_ascii=False), title]
            if not sets:
                return True
            if recipe is not None or title is not None:
                sets.append("updated = ?")
                vals.append(now())
            q = f"UPDATE recipes SET {', '.join(sets)} WHERE id = ? AND user_id = ?"  # noqa: S608 (vaste kolomnamen)
            return c.execute(q, (*vals, rid, uid)).rowcount > 0

    def delete_recipe(self, uid, rid):
        with self.connect() as c:
            return c.execute("DELETE FROM recipes WHERE id = ? AND user_id = ?", (rid, uid)).rowcount > 0

    # --------------------------------------------------------------- delen

    def share_recipe(self, uid, rid):
        with self.connect() as c:
            row = c.execute("SELECT share_token FROM recipes WHERE id = ? AND user_id = ?", (rid, uid)).fetchone()
            if not row:
                return None
            if row["share_token"]:
                return row["share_token"]
            token = new_id(9)
            c.execute("UPDATE recipes SET share_token = ? WHERE id = ? AND user_id = ?", (token, rid, uid))
            return token

    def unshare_recipe(self, uid, rid):
        with self.connect() as c:
            return c.execute("UPDATE recipes SET share_token = NULL WHERE id = ? AND user_id = ?", (rid, uid)).rowcount > 0

    def share_snapshot(self, recipe):
        token = new_id(9)
        with self.connect() as c:
            c.execute("INSERT INTO shares VALUES (?,?,?)", (token, json.dumps(recipe, ensure_ascii=False), now()))
        return token

    def shared(self, token):
        if not token or len(token) > 40:
            return None
        with self.connect() as c:
            row = c.execute("SELECT data FROM recipes WHERE share_token = ?", (token,)).fetchone()
            if not row:
                row = c.execute("SELECT data FROM shares WHERE token = ?", (token,)).fetchone()
        return json.loads(row["data"]) if row else None

    # --------------------------------------------------------------- cache

    def cache_get(self, url):
        with self.connect() as c:
            row = c.execute("SELECT data, fetched FROM import_cache WHERE url = ?", (url,)).fetchone()
        if row and now() - row["fetched"] < CACHE_SECONDS:
            return json.loads(row["data"])
        return None

    def cache_put(self, url, recipe):
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO import_cache VALUES (?,?,?)", (url, json.dumps(recipe, ensure_ascii=False), now()))
            c.execute("DELETE FROM import_cache WHERE fetched < ?", (now() - CACHE_SECONDS,))

    # --------------------------------------------------------------- vertalingen (spaart vertaaltegoed)

    def translation_get(self, key):
        with self.connect() as c:
            row = c.execute("SELECT data FROM translations WHERE key = ?", (key,)).fetchone()
        return json.loads(row["data"]) if row else None

    def translation_put(self, key, recipe):
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO translations VALUES (?,?,?)", (key, json.dumps(recipe, ensure_ascii=False), now()))
            c.execute("DELETE FROM translations WHERE created < ?", (now() - 90 * 86400,))

    # --------------------------------------------------------------- back-up

    # --------------------------------------------------------------- huishouden: elkaars recepten zien

    @staticmethod
    def _naam(row):
        """Hoe een lid heet: de naam, of anders het stuk voor de @ van het e-mailadres."""
        return (row["name"] or "").strip() or row["email"].split("@")[0]

    def huishouden_id(self, uid, c=None):
        if c is None:
            with self.connect() as c2:
                return self.huishouden_id(uid, c2)
        row = c.execute("SELECT huishouden_id FROM huishouden_leden WHERE user_id = ?", (uid,)).fetchone()
        return row[0] if row else None

    def huishouden(self, uid):
        """Mijn huishouden: naam, leden, openstaande uitnodigingen en de link (of None)."""
        t = now()
        with self.connect() as c:
            hid = self.huishouden_id(uid, c)
            if not hid:
                return None
            hh = c.execute("SELECT * FROM huishoudens WHERE id = ?", (hid,)).fetchone()
            leden = [{"id": r["id"], "naam": self._naam(r), "email": r["email"], "ik": r["id"] == uid,
                      "eigenaar": r["id"] == hh["eigenaar"], "sinds": r["sinds"]}
                     for r in c.execute("SELECT u.id, u.name, u.email, l.sinds FROM huishouden_leden l JOIN users u ON u.id = l.user_id "
                                        "WHERE l.huishouden_id = ? ORDER BY l.sinds, u.id", (hid,))]
            open_ = [{"id": r["id"], "email": r["email"], "created": r["created"], "verloopt": r["verloopt"]}
                     for r in c.execute("SELECT * FROM uitnodigingen WHERE huishouden_id = ? AND email IS NOT NULL AND verloopt > ? "
                                        "ORDER BY created DESC", (hid, t))]
            link = c.execute("SELECT token, verloopt FROM uitnodigingen WHERE huishouden_id = ? AND token IS NOT NULL AND verloopt > ?",
                             (hid, t)).fetchone()
        return {"id": hid, "naam": hh["naam"], "ik_eigenaar": hh["eigenaar"] == uid, "leden": leden, "uitnodigingen": open_,
                "link": {"token": link["token"], "verloopt": link["verloopt"]} if link else None}

    def maak_huishouden(self, uid, naam):
        hid = new_id(8)
        t = now()
        with self.connect() as c:
            if self.huishouden_id(uid, c):
                raise ValueError("al_in_huishouden")
            c.execute("INSERT INTO huishoudens(id, naam, eigenaar, created) VALUES (?,?,?,?)", (hid, naam, uid, t))
            c.execute("INSERT INTO huishouden_leden(user_id, huishouden_id, sinds) VALUES (?,?,?)", (uid, hid, t))
        return hid

    def hernoem_huishouden(self, hid, naam):
        with self.connect() as c:
            c.execute("UPDATE huishoudens SET naam = ? WHERE id = ?", (naam, hid))

    def aantal_leden(self, hid):
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM huishouden_leden WHERE huishouden_id = ?", (hid,)).fetchone()[0]

    def nodig_uit(self, hid, van, email):
        """Een uitnodiging op e-mailadres (die staat klaar in de app van wie dat account heeft)."""
        t = now()
        iid = new_id(8)
        with self.connect() as c:
            c.execute("DELETE FROM uitnodigingen WHERE huishouden_id = ? AND email = ?", (hid, email))
            if c.execute("SELECT COUNT(*) FROM uitnodigingen WHERE huishouden_id = ? AND email IS NOT NULL AND verloopt > ?",
                         (hid, t)).fetchone()[0] >= 30:
                raise ValueError("te_veel_uitnodigingen")
            c.execute("INSERT INTO uitnodigingen(id, huishouden_id, van, email, created, verloopt) VALUES (?,?,?,?,?,?)",
                      (iid, hid, van, email, t, t + UITNODIGING_DAGEN * 86400))
        return iid

    def maak_link(self, hid, van):
        """Een nieuwe uitnodigingslink; een oude link werkt daarna niet meer."""
        token = secrets.token_urlsafe(18)
        t = now()
        with self.connect() as c:
            c.execute("DELETE FROM uitnodigingen WHERE huishouden_id = ? AND token IS NOT NULL", (hid,))
            c.execute("INSERT INTO uitnodigingen(id, huishouden_id, van, token, created, verloopt) VALUES (?,?,?,?,?,?)",
                      (new_id(8), hid, van, token, t, t + LINK_DAGEN * 86400))
        return token, t + LINK_DAGEN * 86400

    def trek_link_in(self, hid):
        with self.connect() as c:
            c.execute("DELETE FROM uitnodigingen WHERE huishouden_id = ? AND token IS NOT NULL", (hid,))

    def trek_uitnodiging_in(self, hid, iid):
        with self.connect() as c:
            return c.execute("DELETE FROM uitnodigingen WHERE id = ? AND huishouden_id = ? AND email IS NOT NULL",
                             (iid, hid)).rowcount > 0

    def uitnodigingen_voor(self, uid):
        """Uitnodigingen die voor mij klaarstaan (op mijn e-mailadres), behalve voor het huishouden waar ik al in zit."""
        t = now()
        with self.connect() as c:
            u = c.execute("SELECT email FROM users WHERE id = ?", (uid,)).fetchone()
            if not u:
                return []
            mijn = self.huishouden_id(uid, c)
            return [{"id": r["id"], "huishouden": r["naam"], "van": self._naam(r), "verloopt": r["verloopt"]}
                    for r in c.execute(
                        "SELECT i.id, i.verloopt, h.id AS hid, h.naam, u.name, u.email FROM uitnodigingen i "
                        "JOIN huishoudens h ON h.id = i.huishouden_id JOIN users u ON u.id = i.van "
                        "WHERE i.email = ? AND i.verloopt > ? ORDER BY i.created DESC", (u["email"], t))
                    if r["hid"] != mijn]

    def uitnodiging_voor(self, uid, iid):
        """Een uitnodiging op mijn e-mailadres: {"huishouden_id", "naam"} of None."""
        with self.connect() as c:
            r = c.execute("SELECT i.huishouden_id, h.naam FROM uitnodigingen i JOIN huishoudens h ON h.id = i.huishouden_id "
                          "JOIN users u ON u.email = i.email WHERE i.id = ? AND u.id = ? AND i.verloopt > ?", (iid, uid, now())).fetchone()
        return dict(r) if r else None

    def weiger_uitnodiging(self, uid, iid):
        with self.connect() as c:
            return c.execute("DELETE FROM uitnodigingen WHERE id = ? AND email = (SELECT email FROM users WHERE id = ?)",
                             (iid, uid)).rowcount > 0

    def link_uitnodiging(self, token):
        """Wat een uitnodigingslink is: {"huishouden_id", "naam", "van", "leden", "verloopt"} of None (onbekend of verlopen)."""
        with self.connect() as c:
            r = c.execute("SELECT i.huishouden_id, i.verloopt, h.naam, u.name, u.email FROM uitnodigingen i "
                          "JOIN huishoudens h ON h.id = i.huishouden_id JOIN users u ON u.id = i.van "
                          "WHERE i.token = ? AND i.verloopt > ?", (token, now())).fetchone()
            if not r:
                return None
            leden = c.execute("SELECT COUNT(*) FROM huishouden_leden WHERE huishouden_id = ?", (r["huishouden_id"],)).fetchone()[0]
        return {"huishouden_id": r["huishouden_id"], "naam": r["naam"], "van": self._naam(r), "leden": leden, "verloopt": r["verloopt"]}

    def word_lid(self, uid, hid):
        """Lid worden (een eventueel ander huishouden verlaat je dan). Uitnodigingen voor mij voor dit huishouden vervallen."""
        if self.huishouden_id(uid) not in (None, hid):
            self.verlaat_huishouden(uid)
        with self.connect() as c:
            if not c.execute("SELECT 1 FROM huishoudens WHERE id = ?", (hid,)).fetchone():
                raise ValueError("not_found")
            if c.execute("SELECT 1 FROM huishouden_leden WHERE user_id = ? AND huishouden_id = ?", (uid, hid)).fetchone():
                return
            if c.execute("SELECT COUNT(*) FROM huishouden_leden WHERE huishouden_id = ?", (hid,)).fetchone()[0] >= MAX_LEDEN:
                raise ValueError("huishouden_vol")
            c.execute("INSERT INTO huishouden_leden(user_id, huishouden_id, sinds) VALUES (?,?,?)", (uid, hid, now()))
            c.execute("DELETE FROM uitnodigingen WHERE huishouden_id = ? AND email = (SELECT email FROM users WHERE id = ?)", (hid, uid))

    def verlaat_huishouden(self, uid):
        """Uit het huishouden stappen. Was je de eigenaar, dan wordt het langst zittende lid eigenaar; was je de laatste,
        dan verdwijnt het huishouden (met zijn uitnodigingen)."""
        with self.connect() as c:
            hid = self.huishouden_id(uid, c)
            if not hid:
                return
            c.execute("DELETE FROM huishouden_leden WHERE user_id = ?", (uid,))
            over = c.execute("SELECT user_id FROM huishouden_leden WHERE huishouden_id = ? ORDER BY sinds, user_id LIMIT 1", (hid,)).fetchone()
            if not over:
                c.execute("DELETE FROM huishoudens WHERE id = ?", (hid,))
            else:
                c.execute("UPDATE huishoudens SET eigenaar = ? WHERE id = ? AND eigenaar = ?", (over[0], hid, uid))
                c.execute("UPDATE uitnodigingen SET van = ? WHERE huishouden_id = ? AND van = ?", (over[0], hid, uid))

    # ------------------------------------------------------------------ dobbelsteen
    def dobbelsteen_doet_mee(self, uid):
        """Mogen anderen mijn recepten (zonder naam) via de dobbelsteen tegenkomen? Standaard wel."""
        with self.connect() as c:
            return not c.execute("SELECT 1 FROM dobbelsteen_uit WHERE user_id = ?", (uid,)).fetchone()

    def zet_dobbelsteen(self, uid, mee):
        with self.connect() as c:
            if mee:
                c.execute("DELETE FROM dobbelsteen_uit WHERE user_id = ?", (uid,))
            else:
                c.execute("INSERT OR IGNORE INTO dobbelsteen_uit(user_id) VALUES (?)", (uid,))

    def dobbelsteen(self, uid, keuze, niet=()):
        """Een willekeurig gerecht van deze soort (voorgerecht, hoofdgerecht, nagerecht, snack, bakken): uit je eigen
        recepten en die van iedereen die meedoet. Hetzelfde gerecht bij meer mensen telt één keer, en wat in niet
        staat (de sleutels van wat je net zag) komt pas weer als er niets anders meer is.
        Geeft {"id": id als het je eigen recept is, anders None, "recept": ..., "sleutel": ..., "aantal": ...} of None.
        Een recept van een ander komt zonder naam en zonder notities: alleen het gerecht zelf."""
        from . import labels
        with self.connect() as c:
            waar = "WHERE user_id = ? OR user_id NOT IN (SELECT user_id FROM dobbelsteen_uit)"
            try:
                rijen = c.execute(f"SELECT id, user_id, title, source_url, json_extract(data, '$.labels') AS labels FROM recipes {waar}",  # noqa: S608
                                  (uid,)).fetchall()
            except sqlite3.OperationalError:  # SQLite zonder JSON-functies: dan in Python
                rijen = [{**dict(r), "labels": json.dumps(json.loads(r["data"]).get("labels")) if r["data"] else None}
                         for r in c.execute(f"SELECT id, user_id, title, source_url, data FROM recipes {waar}", (uid,))]  # noqa: S608
            alle = {}
            for r in rijen:
                try:
                    alle[r["id"]] = json.loads(r["labels"]) if r["labels"] else None
                except ValueError:
                    alle[r["id"]] = None
            zonder = [rid for rid, lab in alle.items() if labels.verouderd(lab)][:300]
            if zonder:  # oudere recepten (of betere labels): nu uitrekenen en bewaren
                vragen = ",".join("?" * len(zonder))
                for row in c.execute(f"SELECT id, data FROM recipes WHERE id IN ({vragen})", zonder).fetchall():  # noqa: S608
                    try:
                        data = json.loads(row["data"])
                    except ValueError:
                        continue
                    labels.vul_aan(data)
                    alle[row["id"]] = data["labels"]
                    c.execute("UPDATE recipes SET data = ? WHERE id = ?", (json.dumps(data, ensure_ascii=False), row["id"]))
        groepen = {}
        for r in rijen:
            if labels.dobbelsteen_past(keuze, alle.get(r["id"]) or {}):
                groepen.setdefault(labels.gerecht_sleutel(r["title"], r["source_url"]), []).append(r)
        if not groepen:
            return None
        gezien = set(niet)
        kandidaten = [k for k in groepen if k not in gezien]
        if not kandidaten:  # alles al gezien: opnieuw, maar niet meteen hetzelfde als net
            kandidaten = [k for k in groepen if not niet or k != niet[-1]] or list(groepen)
        sleutel = secrets.choice(kandidaten)
        rij = next((r for r in groepen[sleutel] if r["user_id"] == uid), None) or secrets.choice(groepen[sleutel])
        with self.connect() as c:
            row = c.execute("SELECT data FROM recipes WHERE id = ?", (rij["id"],)).fetchone()
        if not row:
            return None
        recept = json.loads(row["data"])
        eigen = rij["user_id"] == uid
        if not eigen:
            recept.pop("notes", None)  # kan iets persoonlijks zijn
            if not recept.get("source_url"):
                recept.pop("author", None)  # zelf geschreven of uit een eigen kookboek: geen naam
        return {"id": rij["id"] if eigen else None, "recept": recept, "sleutel": sleutel, "aantal": len(groepen)}

    def huishouden_recepten(self, uid):
        """De recepten van de andere leden van mijn huishouden (kort, zoals in de bibliotheek), met van wie ze zijn."""
        from . import labels
        with self.connect() as c:
            hid = self.huishouden_id(uid, c)
            if not hid:
                return []
            uit = []
            for row in c.execute(
                    "SELECT r.id, r.title, r.image, r.source_url, r.created, r.updated, r.data, u.id AS van_id, u.name, u.email "
                    "FROM recipes r JOIN huishouden_leden l ON l.user_id = r.user_id JOIN users u ON u.id = r.user_id "
                    "WHERE l.huishouden_id = ? AND r.user_id != ? ORDER BY r.updated DESC LIMIT 5000", (hid, uid)):
                r = dict(row)
                try:
                    data = json.loads(r.pop("data"))
                except ValueError:
                    data = {}
                r["van"] = {"id": r.pop("van_id"), "naam": self._naam(row)}
                r.pop("name")
                r.pop("email")
                r["tijd"] = labels.tijd(data)
                r["labels"] = {k: v for k, v in (data.get("labels") or {}).items() if k not in ("handmatig", "v")}
                r["zoek"] = labels.zoektekst(data)
                r["porties"] = data.get("servings")
                uit.append(r)
        return uit

    def recept_uit_huishouden(self, uid, rid):
        """Een recept van een ander lid van mijn huishouden (alleen om te lezen), of None."""
        with self.connect() as c:
            row = c.execute(
                "SELECT r.id, r.data, r.created, r.updated, u.id AS van_id, u.name, u.email FROM recipes r "
                "JOIN huishouden_leden l ON l.user_id = r.user_id JOIN huishouden_leden ik ON ik.huishouden_id = l.huishouden_id "
                "JOIN users u ON u.id = r.user_id WHERE r.id = ? AND ik.user_id = ? AND r.user_id != ?", (rid, uid, uid)).fetchone()
        if not row:
            return None
        return {"id": row["id"], "recipe": json.loads(row["data"]), "created": row["created"], "updated": row["updated"],
                "van": {"id": row["van_id"], "naam": self._naam(row)}, "alleen_lezen": True}

    def backup(self, target):
        src = self._raw()
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
