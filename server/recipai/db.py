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
CREATE TABLE IF NOT EXISTS import_cache (
    url     TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    fetched INTEGER NOT NULL
);
"""

SESSION_DAYS = 90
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
                if not isinstance(data.get("labels"), dict):
                    labels.vul_aan(data)  # oudere recepten: één keer uitrekenen en bewaren
                    bijwerken.append((json.dumps(data, ensure_ascii=False), r["id"]))
                r["tijd"] = labels.tijd(data)
                r["labels"] = {k: v for k, v in data["labels"].items() if k != "handmatig"}
                r["zoek"] = labels.zoektekst(data)
                r["porties"] = data.get("servings")
                recipes.append(r)
            if bijwerken:
                c.executemany("UPDATE recipes SET data = ? WHERE id = ?", bijwerken)
        return {"folders": self.folders(uid), "recipes": recipes, "diners": self.diners(uid)}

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

    def backup(self, target):
        src = self._raw()
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
