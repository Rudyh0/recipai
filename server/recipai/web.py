"""De HTTP-server van RecipAI: een JSON-API en de deelpagina's (/r/<code>).

Achter nginx draait hij op 127.0.0.1. Voor lokaal ontwikkelen kan hij ook zelf
de website serveren (met --web).
"""

import html
import json
import mimetypes
import os
import re
import queue
import secrets
import threading
import time
from collections import defaultdict, deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import VERSION, ai, archief, bestanden, browserhulp, labels, ocr, translate
from . import db as db_mod
from .db import DB
from .extract import extract_from_text, extract_recipe, page_text
from .fetch import FetchError, fetch_html, normalise_url
from .model import sanitize_diner, sanitize_recipe

COOKIE = "recipai_sessie"
MAX_BODY = 1024 * 1024
# Een pagina die je eigen browser doorstuurt (bladwijzer "→ RecipAI" of het deelmenu van de iPhone): mag groter zijn.
MAX_PAGINA = 8 * 1024 * 1024
PAGINA_GELDIG = 600  # seconden
IMPORT_TIJD = 110  # seconden voor normaal + browser + archief samen (nginx wacht 120 s)
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,63}$")
TEMPLATES = os.path.join(os.path.dirname(__file__), "templates")


class ApiError(Exception):
    def __init__(self, status, code, extra=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.extra = extra or {}


# ----------------------------------------------------------------------------- snelheidslimieten

class RateLimiter:
    def __init__(self):
        self.lock = threading.Lock()
        self.hits = defaultdict(deque)

    def check(self, key, limit, window):
        t = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < t - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            if len(self.hits) > 50000:  # nooit onbeperkt groeien
                self.hits.clear()
            return True


LIMITS = {
    "login": (10, 600),
    "register": (5, 3600),
    "uitnodigen": (30, 3600),
    "import": (40, 600),
    "ai": (20, 600),
    "translate": (60, 600),
    "browser": (30, 600),
    "share": (30, 3600),
    "bestand": (30, 600),
    "dobbelsteen": (90, 600),
}
MAX_UPLOAD = 40 * 1024 * 1024
# Dezelfde Content-Security-Policy als nginx (install.sh) meestuurt; hier alleen voor de pagina's die deze server
# zelf uitdeelt als hij lokaal ook de website serveert (ontwikkelen en de tests), zodat die zich gedragen als echt.
CSP = ("default-src 'self'; img-src 'self' data: https: http:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; "
       "object-src 'none'")


# ----------------------------------------------------------------------------- server

class Vertaaltaken:
    """Verfijnde vertalingen (taalmodel) lopen op de achtergrond, één tegelijk. De app vraagt de stand op."""

    def __init__(self, db):
        self.db = db
        self.taken = {}  # id -> {"status", "recipe", "t", "sleutel"}
        self.per_sleutel = {}
        self.lock = threading.Lock()
        self.wachtrij = queue.Queue()
        threading.Thread(target=self._werk, daemon=True, name="vertaaltaken").start()

    def start(self, recipe, lang):
        sleutel = json.dumps([lang, recipe], sort_keys=True, ensure_ascii=False)
        with self.lock:
            nu = time.time()
            for k in [k for k, v in self.taken.items() if nu - v["t"] > 3600]:
                self.per_sleutel.pop(self.taken[k]["sleutel"], None)
                del self.taken[k]
            if sleutel in self.per_sleutel and self.taken.get(self.per_sleutel[sleutel], {}).get("status") != "mislukt":
                return self.per_sleutel[sleutel]
            if sum(1 for v in self.taken.values() if v["status"] == "wacht") >= 20:
                raise ApiError(429, "rate_limited")
            taak = secrets.token_urlsafe(12)
            self.taken[taak] = {"status": "wacht", "recipe": None, "t": nu, "sleutel": sleutel}
            self.per_sleutel[sleutel] = taak
        self.wachtrij.put((taak, recipe, lang))
        return taak

    def stand(self, taak):
        with self.lock:
            t = self.taken.get(taak)
            return dict(t) if t else None

    def _werk(self):
        while True:
            taak, recipe, lang = self.wachtrij.get()
            with self.lock:
                self.taken[taak]["status"] = "bezig"
            try:
                uit = {**sanitize_recipe(translate.translate_recipe(recipe, lang, self.db, kwaliteit="beste")), "method": ""}
                status = "klaar"
            except Exception as e:  # noqa: BLE001
                print(f"Verfijnde vertaling mislukt: {e}", flush=True)
                uit, status = None, "mislukt"
            with self.lock:
                self.taken[taak].update(status=status, recipe=uit, t=time.time())


class App:
    def __init__(self, db_path, web_dir=None, registration=True, trust_proxy=True):
        self.db = DB(db_path)
        self.web_dir = os.path.abspath(web_dir) if web_dir else None
        self.registration = registration
        self.trust_proxy = trust_proxy
        self.limiter = RateLimiter()
        self.vertaaltaken = Vertaaltaken(self.db)
        self.bestandtaken = bestanden.Bestandtaken()
        self.paginas = {}  # code -> (tijd, url, html): pagina's die een browser doorstuurde, kort bewaard
        self.paginas_lock = threading.Lock()
        with open(os.path.join(TEMPLATES, "share.html"), encoding="utf-8") as f:
            self.share_template = f.read()


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RecipAI"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        # ------------------------------------------------------------ hulp

        def log_message(self, fmt, *args):  # noqa: D401 (korter logboek)
            if os.environ.get("RECIPAI_LOG", "1") != "0":
                super().log_message(fmt, *args)

        def client_ip(self):
            ip = self.client_address[0]
            if app.trust_proxy and ip in ("127.0.0.1", "::1"):
                ip = self.headers.get("X-Real-IP") or ip
            return ip

        def https(self):
            return self.headers.get("X-Forwarded-Proto", "").lower() == "https"

        def base_url(self):
            host = self.headers.get("Host") or "localhost"
            return ("https://" if self.https() else "http://") + host

        def limit(self, kind):
            n, w = LIMITS[kind]
            if not app.limiter.check(f"{kind}:{self.client_ip()}", n, w):
                raise ApiError(429, "rate_limited")

        def send(self, status, body, ctype="application/json; charset=utf-8", headers=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if ctype.startswith("application/json"):
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                if isinstance(v, list):
                    for x in v:
                        self.send_header(k, x)
                else:
                    self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _rauw(self, n):
            """De inhoud van het verzoek lezen (en onthouden dat dat gebeurd is)."""
            self._gelezen = True
            return self.rfile.read(n) if n else b""

        def _afronden(self):
            """Na het antwoord: inhoud die niemand las (een fout vóór het lezen, of een verzoek dat hem niet nodig
            had) alsnog weghalen. Anders begint het volgende verzoek over dezelfde verbinding midden in die inhoud."""
            if self.__dict__.get("_gelezen"):
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                n = 0
            if n <= 0:
                return
            if n > 256 * 1024:
                self.close_connection = True  # groot (een upload): niet lezen, gewoon de verbinding sluiten
                return
            try:
                self.rfile.read(n)
            except OSError:
                self.close_connection = True

        def body(self, max_bytes=MAX_BODY):
            if "_body" in self.__dict__:
                return self._body
            n = int(self.headers.get("Content-Length") or 0)
            if n > max_bytes:
                self.close_connection = True
                raise ApiError(413, "too_large")
            raw = self._rauw(n)
            self._body = {}
            if not raw:
                return self._body
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as e:
                raise ApiError(400, "bad_json") from e
            if not isinstance(data, dict):
                raise ApiError(400, "bad_json")
            self._body = data
            return data

        def token(self):
            c = cookies.SimpleCookie()
            try:
                c.load(self.headers.get("Cookie") or "")
            except cookies.CookieError:
                return None
            m = c.get(COOKIE)
            return m.value if m else None

        def user(self):
            if not hasattr(self, "_user"):
                self._user = app.db.session_user(self.token())
            return self._user

        def need_user(self):
            u = self.user()
            if not u:
                raise ApiError(401, "login_required")
            return u

        def session_cookie(self, token, max_age):
            parts = [f"{COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={max_age}"]
            if self.https():
                parts.append("Secure")
            return "; ".join(parts)

        def check_csrf(self):
            # Een eigen header kan een andere website niet meesturen zonder CORS, en CORS staat uit.
            if self.headers.get("X-RecipAI") != "1":
                raise ApiError(403, "csrf")
            origin = self.headers.get("Origin")
            if origin:
                host = urlsplit(origin).netloc
                if host and host != (self.headers.get("Host") or ""):
                    raise ApiError(403, "csrf")

        # ------------------------------------------------------------ HTTP-methodes

        def do_GET(self):
            self.route("GET")

        def do_HEAD(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def do_PUT(self):
            self.route("PUT")

        def do_PATCH(self):
            self.route("PATCH")

        def do_DELETE(self):
            self.route("DELETE")

        def route(self, method):
            # Met keep-alive handelt dezelfde handler meerdere verzoeken af: niets van een vorig verzoek onthouden.
            for k in ("_user", "_gelezen", "_body"):
                self.__dict__.pop(k, None)
            path = urlsplit(self.path).path
            try:
                return self._route(method, path)
            finally:
                self._afronden()

        def _route(self, method, path):
            try:
                if path == "/api/ontvang" and method == "POST":
                    # Van een andere site (bladwijzer) of uit de Opdrachten-app (iPhone): bewust zonder CSRF-kopregel.
                    # Er hangt niets aan je account aan: de pagina wordt alleen even bewaard onder een eenmalige code.
                    return self.ontvang()
                if path.startswith("/api/"):
                    if method != "GET":
                        self.check_csrf()
                    return self.api(method, path[5:])
                if method == "GET" and path.startswith("/r/"):
                    return self.share_page(path[3:].strip("/"))
                if method == "GET" and app.web_dir:
                    return self.static(path)
                self.send(404, {"error": "not_found"})
            except ApiError as e:
                self.send(e.status, {"error": e.code, **e.extra})
            except BrokenPipeError:
                pass
            except Exception as e:  # noqa: BLE001
                self.log_error("Fout: %r", e)
                import traceback
                traceback.print_exc()
                try:
                    self.send(500, {"error": "server_error"})
                except OSError:
                    pass

        # ------------------------------------------------------------ API

        def api(self, method, p):
            parts = [x for x in p.split("/") if x]
            key = (method, parts[0] if parts else "")
            n = len(parts)

            if key == ("GET", "status"):
                return self.send(200, {"ok": True, "version": VERSION, "ai": ai.enabled(), "translate": translate.enabled(),
                                   "translate_beste": translate.beste_beschikbaar(), "ocr": ocr.beschikbaar(),
                                       "registration": app.registration})

            # Account
            if key == ("GET", "me"):
                u = self.user()
                return self.send(200, {"user": self.user_json(u) if u else None})
            if key == ("POST", "register"):
                return self.register()
            if key == ("POST", "login"):
                return self.login()
            if key == ("POST", "logout"):
                t = self.token()
                if t:
                    app.db.delete_session(t)
                return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie("", 0)})
            if key == ("PATCH", "me"):
                return self.update_me()
            if method == "POST" and parts == ["me", "password"]:
                return self.change_password()
            if key == ("DELETE", "me"):
                return self.delete_me()

            # Recepten uitlezen
            if key == ("POST", "import"):
                return self.import_url()
            if key == ("POST", "import-pagina"):
                return self.import_pagina()
            if key == ("POST", "import-html"):
                return self.import_html()
            if key == ("POST", "import-text"):
                return self.import_text()
            if key == ("POST", "translate"):
                return self.translate()
            if key == ("POST", "bestand") and n == 1:
                return self.bestand()
            if method == "GET" and n == 2 and parts[0] == "bestand":
                return self.bestand_stand(parts[1])
            if method == "GET" and n == 2 and parts[0] == "translate":
                t = app.vertaaltaken.stand(parts[1])
                if not t:
                    raise ApiError(404, "not_found")
                return self.send(200, {"status": t["status"], "recipe": t["recipe"], "beste": t["status"] == "klaar"}
                                 if t["status"] == "klaar" else {"status": t["status"], "job": parts[1] if t["status"] != "mislukt" else None})

            # Bibliotheek
            if key == ("GET", "library"):
                return self.send(200, app.db.library(self.need_user()["id"]))
            if key == ("POST", "recipes") and n == 1:
                return self.save_recipe()
            if parts[:1] == ["recipes"] and n == 2:
                return self.recipe(method, parts[1])
            if parts[:1] == ["recipes"] and n == 3 and parts[2] == "share":
                uid = self.need_user()["id"]
                if method == "POST":
                    token = app.db.share_recipe(uid, parts[1])
                    if not token:
                        raise ApiError(404, "not_found")
                    return self.send(200, {"token": token, "url": f"{self.base_url()}/r/{token}"})
                if method == "DELETE":
                    app.db.unshare_recipe(uid, parts[1])
                    return self.send(200, {"ok": True})
            if key == ("POST", "share"):
                self.limit("share")
                try:
                    r = sanitize_recipe(self.body().get("recipe"))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                token = app.db.share_snapshot(r)
                return self.send(200, {"token": token, "url": f"{self.base_url()}/r/{token}"})
            if key == ("GET", "shared") and n == 2:
                r = app.db.shared(parts[1])
                if not r:
                    raise ApiError(404, "not_found")
                return self.send(200, {"recipe": r})

            # Diners: meerdere recepten bij elkaar, met één boodschappenlijst
            if key == ("POST", "diners") and n == 1:
                uid = self.need_user()["id"]
                try:
                    diner = sanitize_diner(self.body().get("diner"))
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                if app.db.count_diners(uid) >= 500:
                    raise ApiError(400, "too_many")
                return self.send(200, {"id": app.db.save_diner(uid, diner), "diner": diner})
            if key == ("GET", "diners") and n == 1:
                return self.send(200, {"diners": app.db.diners(self.need_user()["id"])})
            if parts[:1] == ["diners"] and n == 2:
                uid = self.need_user()["id"]
                if method == "GET":
                    d = app.db.get_diner(uid, parts[1])
                    if not d:
                        raise ApiError(404, "not_found")
                    return self.send(200, d)
                if method in ("PUT", "PATCH"):
                    try:
                        diner = sanitize_diner(self.body().get("diner"))
                    except ValueError as e:
                        raise ApiError(400, str(e)) from e
                    if not app.db.update_diner(uid, parts[1], diner):
                        raise ApiError(404, "not_found")
                    return self.send(200, app.db.get_diner(uid, parts[1]))
                if method == "DELETE":
                    if not app.db.delete_diner(uid, parts[1]):
                        raise ApiError(404, "not_found")
                    return self.send(200, {"ok": True})
                raise ApiError(405, "method")

            # Huishouden: elkaars recepten zien
            if parts[:1] == ["huishouden"]:
                return self.huishouden_api(method, parts[1:])
            if key == ("GET", "dobbelsteen") and n == 1:
                return self.dobbelsteen()
            if parts[:1] == ["uitnodigingen"] and n == 2:
                return self.mijn_uitnodiging(method, parts[1])

            # Mappen
            if key == ("POST", "folders") and n == 1:
                uid = self.need_user()["id"]
                name = self.folder_name(self.body().get("name"))
                if len(app.db.folders(uid)) >= 200:
                    raise ApiError(400, "too_many")
                return self.send(200, {"folder": app.db.create_folder(uid, name)})
            if key == ("PUT", "folders") and n == 2 and parts[1] == "order":
                uid = self.need_user()["id"]
                ids = self.body().get("ids") or []
                app.db.reorder_folders(uid, [str(i) for i in ids][:500])
                return self.send(200, {"ok": True})
            if parts[:1] == ["folders"] and n == 2:
                uid = self.need_user()["id"]
                if method == "PATCH":
                    ok = app.db.rename_folder(uid, parts[1], self.folder_name(self.body().get("name")))
                elif method == "DELETE":
                    q = parse_qs(urlsplit(self.path).query)
                    ok = app.db.delete_folder(uid, parts[1], with_recipes=q.get("recepten", ["0"])[0] == "1")
                else:
                    raise ApiError(405, "method")
                if not ok:
                    raise ApiError(404, "not_found")
                return self.send(200, {"ok": True})

            raise ApiError(404, "not_found")

        @staticmethod
        def user_json(u):
            return {"id": u["id"], "email": u["email"], "name": u["name"], "lang": u["lang"], "units": u["units"], "theme": u["theme"],
                    "dobbelsteen": app.db.dobbelsteen_doet_mee(u["id"])}

        def dobbelsteen(self):
            """Een willekeurig gerecht (?soort=voorgerecht|hoofdgerecht|nagerecht|snack|bakken), ook van anderen,
            zonder te zeggen van wie. ?niet=sleutel,sleutel: wat je net zag, liever niet meteen weer."""
            from . import labels
            u = self.need_user()
            if not app.limiter.check(f"dobbelsteen:{u['id']}", *LIMITS["dobbelsteen"]):
                raise ApiError(429, "rate_limited")
            q = parse_qs(urlsplit(self.path).query)
            keuze = (q.get("soort") or [""])[0]
            if keuze not in labels.DOBBELSTEEN:
                raise ApiError(400, "soort_onbekend")
            niet = [x for x in (q.get("niet") or [""])[0].split(",") if re.fullmatch(r"[0-9a-f]{12}", x)][-40:]
            # Nog niets van deze soort: gewoon een antwoord (geen fout), de app laat dan de andere soorten zien
            return self.send(200, app.db.dobbelsteen(u["id"], keuze, niet) or {"leeg": True})

        @staticmethod
        def folder_name(v):
            name = re.sub(r"\s+", " ", str(v or "")).strip()[:60]
            if not name:
                raise ApiError(400, "name_required")
            return name

        # ------------------------------------------------------------ account

        def register(self):
            if not app.registration:
                raise ApiError(403, "registration_closed")
            self.limit("register")
            b = self.body()
            email = str(b.get("email") or "").strip()
            pw = str(b.get("password") or "")
            name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:60]
            if not EMAIL_RE.match(email):
                raise ApiError(400, "email_invalid")
            if len(pw) < 8:
                raise ApiError(400, "password_short")
            if len(pw) > 200:
                raise ApiError(400, "password_long")
            if app.db.user_by_email(email):
                raise ApiError(409, "email_taken")
            lang = b.get("lang") if b.get("lang") in ("nl", "en") else "nl"
            units = b.get("units") if b.get("units") in ("metric", "us") else "metric"
            uid = app.db.create_user(email, name or email.split("@")[0], pw, lang, units)
            token = app.db.create_session(uid)
            u = app.db.user_by_id(uid)
            return self.send(200, {"user": self.user_json(u)},
                             headers={"Set-Cookie": self.session_cookie(token, 90 * 86400)})

        def login(self):
            self.limit("login")
            b = self.body()
            u = app.db.verify_login(str(b.get("email") or "").strip(), str(b.get("password") or "")[:200])
            if not u:
                raise ApiError(401, "login_failed")
            token = app.db.create_session(u["id"])
            return self.send(200, {"user": self.user_json(u)},
                             headers={"Set-Cookie": self.session_cookie(token, 90 * 86400)})

        def update_me(self):
            u = self.need_user()
            b = self.body()
            f = {}
            if "name" in b:
                f["name"] = re.sub(r"\s+", " ", str(b["name"] or "")).strip()[:60] or u["name"]
            if b.get("lang") in ("nl", "en"):
                f["lang"] = b["lang"]
            if b.get("units") in ("metric", "us"):
                f["units"] = b["units"]
            if b.get("theme") in ("system", "dark", "light"):
                f["theme"] = b["theme"]
            if isinstance(b.get("dobbelsteen"), bool):
                app.db.zet_dobbelsteen(u["id"], b["dobbelsteen"])
            app.db.update_user(u["id"], **f)
            return self.send(200, {"user": self.user_json(app.db.user_by_id(u["id"]))})

        def change_password(self):
            u = self.need_user()
            self.limit("login")
            b = self.body()
            if not app.db.check_password(str(b.get("old") or ""), u["pw_hash"]):
                raise ApiError(401, "login_failed")
            new = str(b.get("new") or "")
            if len(new) < 8:
                raise ApiError(400, "password_short")
            app.db.set_password(u["id"], new)
            token = app.db.create_session(u["id"])
            return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie(token, 90 * 86400)})

        def delete_me(self):
            u = self.need_user()
            self.limit("login")
            if not app.db.check_password(str(self.body().get("password") or ""), u["pw_hash"]):
                raise ApiError(401, "login_failed")
            app.db.delete_user(u["id"])
            return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie("", 0)})

        # ------------------------------------------------------------ uitlezen

        def import_url(self):
            """Een recept van een link: eerst gewoon ophalen, dan via de browserhulp (sites die een gewone aanvraag
            weigeren of het recept met JavaScript tonen), dan een bewaarde kopie uit het Internet Archive. Lukt
            dat allemaal niet, dan zegt de foutmelding wat er geprobeerd is (de app wijst dan je eigen browser aan)."""
            self.limit("import")
            b = self.body()
            try:
                url = normalise_url(b.get("url"))
            except FetchError as e:
                raise ApiError(400, e.code) from e
            if not b.get("fresh"):
                cached = app.db.cache_get(url)
                if cached:
                    return self.send(200, {"recipe": cached, "cached": True})
            lang = "en-US,en;q=0.9" if b.get("lang") == "en" else "nl-NL,nl;q=0.9,en;q=0.8"
            taal = "en" if b.get("lang") == "en" else "nl"
            deadline = time.time() + IMPORT_TIJD
            geprobeerd = {"browser": False, "archief": False}
            fout = None  # de eerste echte reden waarom het niet lukte

            def uitlezen(text, final_url):
                nonlocal fout
                try:
                    return self.recept_uit_html(text, final_url)
                except ApiError as e:
                    if e.code != "no_recipe":
                        raise
                    fout = fout or "no_recipe"
                    return None

            recipe = None
            try:
                final_url, text = fetch_html(url, accept_language=lang)
                recipe = uitlezen(text, final_url)
            except FetchError as e:
                self.log_error("Ophalen mislukt %s: %s", url, e)
                if e.code in ("invalid_url", "blocked_host", "too_large", "not_html"):
                    raise ApiError(422, e.code, {"ai": ai.enabled()}) from e
                fout = e.code
            # Geweigerd, of geen recept (misschien pas met JavaScript): met een echte browser.
            if recipe is None and fout in ("blocked_by_site", "no_recipe", "timeout") and browserhulp.beschikbaar() \
                    and time.time() < deadline - 20:
                geprobeerd["browser"] = True
                try:
                    final_url, text = self.via_browser(url, taal, timeout=min(75, deadline - time.time() - 15))
                    recipe = uitlezen(text, final_url)
                except ApiError as e:
                    if e.code == "rate_limited":
                        raise
            # Nog steeds niets: een bewaarde kopie uit het Internet Archive (RecipAI bezoekt de site dan niet).
            if recipe is None and fout in ("blocked_by_site", "no_recipe", "timeout", "unreachable", "not_found", "http_error") \
                    and archief.aan() and time.time() < deadline - 5:
                geprobeerd["archief"] = True
                gelezen = {}

                def bruikbaar(html_text):
                    # Alleen een kopie met een recept telt; anders probeert het archief een oudere goede kopie
                    gelezen["recipe"] = uitlezen(html_text, url)
                    return gelezen["recipe"] is not None
                try:
                    html_text, ts, archief_url = archief.haal(url, deadline=deadline, controle=bruikbaar)
                    recipe = gelezen.get("recipe")
                    if recipe is not None:
                        recipe["via"] = f"archief:{archief.datum(ts)}"
                        self.log_message("Uit het archief (%s): %s", ts, url)
                except FetchError as e:
                    self.log_error("Ook niet in het archief %s: %s (%s)", url, e, "; ".join(archief.haal.fouten))
                    if e.code == "archief_druk":
                        # Het archief weert de server even (te veel aanvragen): je eigen browser kan de kopie wel openen.
                        geprobeerd["archief"] = "druk"
                        geprobeerd["archief_url"] = e.detail if str(e.detail).startswith("http") else ""
                        geprobeerd["archief_wacht"] = archief.wachttijd()
                        geprobeerd["archief_sinds"] = int(archief.geweigerd_sinds())
            if recipe is None:
                raise ApiError(422, fout or "no_recipe", {"ai": ai.enabled(), **geprobeerd})
            app.db.cache_put(url, recipe)
            return self.send(200, {"recipe": recipe})

        def via_browser(self, url, taal, timeout=75):
            if not app.limiter.check(f"browser:{self.client_ip()}", *LIMITS["browser"]):
                raise ApiError(429, "rate_limited")
            try:
                return browserhulp.open_pagina(url, taal, timeout=max(15, timeout))
            except FetchError as e:
                self.log_error("Ook via de browser mislukt %s: %s", url, e)
                raise ApiError(422, e.code, {"ai": ai.enabled()}) from e

        def recept_uit_html(self, text, final_url):
            """Het recept uit een pagina halen (met de AI-hulp als laatste redmiddel, als die aan staat)."""
            recipe, root, meta = extract_recipe(text, final_url)
            if recipe is None and ai.enabled():
                if not app.limiter.check(f"ai:{self.client_ip()}", *LIMITS["ai"]):
                    raise ApiError(429, "rate_limited")
                try:
                    r = ai.extract_with_ai(page_text(root), final_url, meta.get("og:title") or meta.get("title", ""))
                    if r:
                        from .extract import finalize
                        recipe = finalize(r, final_url, meta)
                        recipe["method"] = "ai"
                except ai.AIError as e:
                    self.log_error("AI mislukt: %s", e)
            if recipe is None:
                raise ApiError(422, "no_recipe", {"ai": ai.enabled()})
            recipe = {**sanitize_recipe(recipe), "method": recipe.get("method", "")}
            recipe["lang"] = translate.detect_lang(recipe, meta.get("lang", ""))
            return recipe

        # ------------------------------------------------------------ pagina's uit de browser van de gebruiker
        # Laat een site RecipAI helemaal niet binnen, dan stuurt je eigen browser de pagina door zoals hij hem al heeft
        # geladen: met de bladwijzer "→ RecipAI" (computer) of "Naar RecipAI" in het deelmenu (iPhone, Opdrachten).
        # RecipAI bezoekt de site in dat geval niet.

        def _bewaar_pagina(self, url, html_text):
            try:
                url = normalise_url(url) if url else ""
            except FetchError:
                url = ""
            code = secrets.token_urlsafe(18)
            nu = time.time()
            with app.paginas_lock:
                for k in [k for k, v in app.paginas.items() if nu - v[0] > PAGINA_GELDIG]:
                    del app.paginas[k]
                while len(app.paginas) >= 30:
                    del app.paginas[min(app.paginas, key=lambda k: app.paginas[k][0])]
                app.paginas[code] = (nu, url, html_text)
            return code

        def _eigen_adres(self):
            host = self.headers.get("Host") or ""
            if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}(?::\d{1,5})?", host):
                host = "localhost"
            proto = (self.headers.get("X-Forwarded-Proto") or "").lower() if app.trust_proxy else ""
            if proto not in ("http", "https"):
                proto = "http" if host.split(":")[0] in ("localhost", "127.0.0.1") else "https"
            return f"{proto}://{host}"

        def ontvang(self):
            """POST /api/ontvang: een pagina uit je eigen browser.
            - Formulier (bladwijzer): bewaart de pagina even en stuurt de browser door naar /import?pagina=<code>.
            - JSON {url, html} (deelmenu van de iPhone, Opdrachten-app): antwoordt met het adres dat de opdracht
              daarna opent (platte tekst); bij een fout een adres dat de fout laat zien."""
            ctype = (self.headers.get("Content-Type") or "").lower()
            formulier = "application/x-www-form-urlencoded" in ctype

            def terug(waar):
                if formulier:
                    return self.send(303, b"", "text/plain; charset=utf-8", headers={"Location": waar, "Cache-Control": "no-store"})
                return self.send(200, (self._eigen_adres() + waar).encode(), "text/plain; charset=utf-8",
                                 headers={"Cache-Control": "no-store"})
            if not app.limiter.check(f"import:{self.client_ip()}", *LIMITS["import"]):
                return terug("/import?fout=rate_limited")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_PAGINA:
                self.close_connection = True
                return terug("/import?fout=too_large")
            raw = self._rauw(n)
            if formulier:
                velden = parse_qs(raw.decode("utf-8", "replace"), max_num_fields=5)
                url, pagina = (velden.get("url") or [""])[0], (velden.get("html") or [""])[0]
            else:
                try:
                    d = json.loads(raw.decode("utf-8", "replace").strip() or "{}")
                    if isinstance(d, str):  # de opdracht stuurde de tekst nog eens als JSON-tekst
                        d = json.loads(d)
                except ValueError:
                    d = {}
                d = d if isinstance(d, dict) else {}
                url, pagina = str(d.get("url") or ""), str(d.get("html") or "")
            if len(pagina) < 100:
                return terug("/import?fout=no_recipe")
            return terug("/import?pagina=" + self._bewaar_pagina(url, pagina))

        def import_pagina(self):
            """POST /api/import-pagina {pagina}: de doorgestuurde pagina uitlezen (één keer)."""
            self.limit("import")
            code = str(self.body().get("pagina") or "")
            with app.paginas_lock:
                item = app.paginas.pop(code, None)
            if not item or time.time() - item[0] > PAGINA_GELDIG:
                raise ApiError(410, "page_expired")
            _, url, html_text = item
            return self.send(200, {"recipe": self._doorgestuurd(html_text, url)})

        def _doorgestuurd(self, html_text, url):
            """Een pagina uit je eigen browser uitlezen. Komt hij van web.archive.org (de kopie die de app aanwees),
            dan geldt het oorspronkelijke adres, met de datum van de kopie."""
            orig, ts = archief.origineel(url)
            recipe = self.recept_uit_html(html_text, orig or url)
            if orig:
                recipe["source_url"] = orig
                recipe["via"] = f"archief:{archief.datum(ts)}"
            else:
                recipe["via"] = "eigen-browser"
            return recipe

        def import_html(self):
            """POST /api/import-html {url, html}: hetzelfde, via de app zelf (als de receptsite geen formulieren
            naar buiten toestaat, stuurt de bladwijzer de pagina met een bericht naar het RecipAI-venster)."""
            self.limit("import")
            b = self.body(MAX_PAGINA)
            html_text = str(b.get("html") or "")
            if len(html_text) < 100:
                raise ApiError(400, "no_recipe")
            try:
                url = normalise_url(str(b.get("url") or "")) if b.get("url") else ""
            except FetchError:
                url = ""
            return self.send(200, {"recipe": self._doorgestuurd(html_text, url)})

        # ------------------------------------------------------------ bestanden (foto's, PDF, Word)

        def formulier(self, max_bytes):
            """multipart/form-data -> {"velden": {naam: tekst}, "bestanden": [(bestandsnaam, bytes)]}"""
            from email.parser import BytesParser
            from email.policy import HTTP
            ctype = self.headers.get("Content-Type") or ""
            if not ctype.lower().startswith("multipart/form-data") or "boundary=" not in ctype:
                raise ApiError(400, "bad_form")
            n = int(self.headers.get("Content-Length") or 0)
            if n > max_bytes:
                self.close_connection = True
                raise ApiError(413, "bestand_te_groot")
            raw = self._rauw(n)
            try:
                msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + ctype.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
            except Exception as e:  # noqa: BLE001
                raise ApiError(400, "bad_form") from e
            velden, files = {}, []
            if not msg.is_multipart():
                raise ApiError(400, "bad_form")
            for part in msg.iter_parts():
                naam = part.get_param("name", header="content-disposition")
                data = part.get_payload(decode=True) or b""
                bestandsnaam = part.get_filename()
                if bestandsnaam is not None:
                    if data:
                        files.append((bestandsnaam[:200], data))
                elif naam:
                    velden[naam] = data.decode("utf-8", "replace")[:20000]
            return {"velden": velden, "bestanden": files}

        def bestand(self):
            self.limit("bestand")
            f = self.formulier(MAX_UPLOAD)
            if not f["bestanden"]:
                raise ApiError(400, "geen_bestand")
            if len(f["bestanden"]) > bestanden.MAX_BESTANDEN:
                raise ApiError(400, "te_veel_bestanden")
            try:
                # Kaders die je zelf op de foto's aanwees: alleen die stukken lezen
                gebieden = None
                if f["velden"].get("gebieden"):
                    try:
                        ruw = json.loads(f["velden"]["gebieden"])
                    except ValueError as e:
                        raise bestanden.BestandFout("gebieden_ongeldig") from e
                    gebieden = bestanden.controleer_gebieden(ruw, len(f["bestanden"]))
                tid = app.bestandtaken.start(f["bestanden"], gebieden)
            except bestanden.BestandFout as e:
                raise ApiError(429 if e.code == "te_druk" else 400, e.code) from e
            return self.send(200, {"job": tid, "ocr": ocr.beschikbaar()})

        def bestand_stand(self, tid):
            t = app.bestandtaken.stand(tid) if re.fullmatch(r"[A-Za-z0-9_-]{8,40}", tid or "") else None
            if not t:
                raise ApiError(404, "not_found")
            if t["status"] == "klaar" and "deel" in t:
                # Alleen de aangewezen stukken: die komen in het recept dat je aan het nakijken bent
                delen = (t.get("info") or {}).get("delen") or []
                schoon = sanitize_recipe({**t["deel"], "title": t["deel"].get("title") or "-"})
                velden = {"titel": ["title"], "ingredienten": ["ingredient_groups"], "bereiding": ["instruction_groups"],
                          "porties": ["servings"], "bereidingstijd": ["prep_min"], "kooktijd": ["cook_min"],
                          "omschrijving": ["description"], "tip": ["notes"]}
                deel = {k: schoon[k] for rol in delen for k in velden.get(rol, []) if k in schoon}
                for k in ("prep_min", "cook_min", "total_min", "servings"):  # ook als ze in een ander kader stonden
                    if t["deel"].get(k) and schoon.get(k):
                        deel[k] = schoon[k]
                return self.send(200, {"status": "klaar", "deel": deel, "delen": delen, "onzeker": t.get("onzeker") or []})
            if t["status"] == "klaar":
                try:
                    recipe = {**sanitize_recipe(t["recipe"]), "method": "bestand"}
                except ValueError as e:
                    raise ApiError(422, "geen_recept") from e
                recipe["lang"] = translate.detect_lang(recipe)
                return self.send(200, {"status": "klaar", "recipe": recipe, "onzeker": t.get("onzeker") or [], "info": t.get("info") or {}})
            if t["status"] == "mislukt":
                return self.send(200, {"status": "mislukt", "error": t.get("error") or "bestand_onleesbaar"})
            return self.send(200, {"status": t["status"], "stap": t.get("stap"), "pagina": t.get("pagina"), "van": t.get("van")})

        def import_text(self):
            self.limit("import")
            text = str(self.body().get("text") or "")[:60000]
            if len(text.strip()) < 20:
                raise ApiError(400, "text_short")
            recipe = None
            if ai.enabled():
                if not app.limiter.check(f"ai:{self.client_ip()}", *LIMITS["ai"]):
                    raise ApiError(429, "rate_limited")
                try:
                    recipe = ai.extract_with_ai(text[:24000])
                except ai.AIError as e:
                    self.log_error("AI mislukt: %s", e)
            if recipe is None:
                recipe = extract_from_text(text)
            if recipe is None:
                raise ApiError(422, "no_recipe", {"ai": ai.enabled()})
            out = {**sanitize_recipe(recipe), "method": recipe.get("method", "text")}
            out["lang"] = translate.detect_lang(out)
            return self.send(200, {"recipe": out})

        def translate(self):
            if not translate.enabled():
                raise ApiError(400, "translate_disabled")
            self.limit("translate")
            b = self.body()
            lang = b.get("lang") if b.get("lang") in ("nl", "en") else "nl"
            try:
                r = sanitize_recipe(b.get("recipe"))
            except ValueError as e:
                raise ApiError(400, str(e)) from e
            if not r.get("lang"):
                r["lang"] = translate.detect_lang(r)
            if r["lang"] == lang:
                return self.send(200, {"recipe": r})
            beste = translate.beste_beschikbaar()
            if beste:
                # Al eerder verfijnd? Dan meteen die vertaling.
                klaar = translate.bewaarde_vertaling(r, lang, app.db, "beste")
                if klaar:
                    return self.send(200, {"recipe": {**sanitize_recipe(klaar), "method": ""}, "beste": True})
            if b.get("kwaliteit") == "beste":
                if not beste:
                    raise ApiError(400, "translate_disabled")
                return self.send(202, {"job": app.vertaaltaken.start(r, lang)})
            try:
                out = translate.translate_recipe(r, lang, app.db)
            except (translate.TranslateError, ai.AIError, ValueError) as e:
                self.log_error("Vertalen mislukt: %s", e)
                raise ApiError(502, "translate_failed") from e
            return self.send(200, {"recipe": {**sanitize_recipe(out), "method": out.get("method", "")}})

        # ------------------------------------------------------------ recepten

        def save_recipe(self):
            uid = self.need_user()["id"]
            b = self.body()
            try:
                r = sanitize_recipe(b.get("recipe"))
            except ValueError as e:
                raise ApiError(400, str(e)) from e
            fid = b.get("folder_id") or None
            if fid and not app.db.folder_owned(uid, fid):
                fid = None
            if app.db.count_recipes(uid) >= 5000:
                raise ApiError(400, "too_many")
            labels.vul_aan(r)
            rid = app.db.save_recipe(uid, r, fid)
            return self.send(200, {"id": rid, "recipe": r})

        def recipe(self, method, rid):
            uid = self.need_user()["id"]
            if method == "GET":
                # Een eigen recept, of een van iemand uit je huishouden (alleen lezen: bewerken maakt een kopie)
                r = app.db.get_recipe(uid, rid) or app.db.recept_uit_huishouden(uid, rid)
                if not r:
                    raise ApiError(404, "not_found")
                return self.send(200, r)
            if method in ("PUT", "PATCH"):
                b = self.body()
                recipe = None
                if "recipe" in b:
                    try:
                        recipe = labels.vul_aan(sanitize_recipe(b["recipe"]))
                    except ValueError as e:
                        raise ApiError(400, str(e)) from e
                folder = False
                if "folder_id" in b:
                    folder = b["folder_id"] or None
                    if folder and not app.db.folder_owned(uid, folder):
                        raise ApiError(404, "not_found")
                title = None
                if "title" in b:
                    title = re.sub(r"\s+", " ", str(b["title"] or "")).strip()[:200]
                    if not title:
                        raise ApiError(400, "name_required")
                if not app.db.update_recipe(uid, rid, recipe=recipe, folder_id=folder, title=title):
                    raise ApiError(404, "not_found")
                return self.send(200, app.db.get_recipe(uid, rid))
            if method == "DELETE":
                if not app.db.delete_recipe(uid, rid):
                    raise ApiError(404, "not_found")
                return self.send(200, {"ok": True})
            raise ApiError(405, "method")

        # ------------------------------------------------------------ huishouden

        @staticmethod
        def huishouden_naam(v):
            naam = re.sub(r"\s+", " ", str(v or "")).strip()[:60]
            if not naam:
                raise ApiError(400, "name_required")
            return naam

        def mijn_huishouden(self, u):
            """Het huishouden van u; maakt er een als je er nog geen hebt (bij de eerste uitnodiging)."""
            hid = app.db.huishouden_id(u["id"])
            if not hid:
                naam = (u["name"] or "").strip() or u["email"].split("@")[0]
                hid = app.db.maak_huishouden(u["id"], f"Huishouden van {naam}"[:60] if u["lang"] != "en" else f"{naam}'s household"[:60])
            return hid

        def huishouden_stand(self, uid):
            return {"huishouden": app.db.huishouden(uid), "uitnodigingen": app.db.uitnodigingen_voor(uid)}

        def link_url(self, token):
            return f"{self.base_url()}/huishouden/doe-mee/{token}"

        def huishouden_api(self, method, rest):
            # Een uitnodigingslink bekijken mag zonder account (je ziet alleen de naam en wie je uitnodigt)
            if rest[:1] == ["doe-mee"] and len(rest) == 2:
                info = app.db.link_uitnodiging(rest[1]) if re.fullmatch(r"[A-Za-z0-9_\-]{10,40}", rest[1]) else None
                if not info:
                    raise ApiError(404, "uitnodiging_verlopen")
                if method == "GET":
                    u = self.user()
                    mijn = app.db.huishouden_id(u["id"]) if u else None
                    return self.send(200, {"naam": info["naam"], "van": info["van"], "leden": info["leden"],
                                           "al_lid": mijn == info["huishouden_id"],
                                           "ander_huishouden": bool(mijn) and mijn != info["huishouden_id"]})
                if method == "POST":
                    uid = self.need_user()["id"]
                    return self.doe_mee(uid, info["huishouden_id"])
                raise ApiError(405, "method")
            u = self.need_user()
            uid = u["id"]
            if not rest:
                if method == "GET":
                    return self.send(200, self.huishouden_stand(uid))
                if method == "PATCH":
                    hh = app.db.huishouden(uid)
                    if not hh:
                        raise ApiError(404, "not_found")
                    if not hh["ik_eigenaar"]:
                        raise ApiError(403, "alleen_eigenaar")
                    app.db.hernoem_huishouden(hh["id"], self.huishouden_naam(self.body().get("naam")))
                    return self.send(200, self.huishouden_stand(uid))
                raise ApiError(405, "method")
            if rest == ["uitnodigingen"] and method == "POST":
                self.limit("uitnodigen")
                email = str(self.body().get("email") or "").strip()
                if not EMAIL_RE.match(email):
                    raise ApiError(400, "email_invalid")
                if email.lower() == u["email"].lower():
                    raise ApiError(400, "zelf_uitnodigen")
                ander = app.db.user_by_email(email)
                if not ander:
                    # Geen account met dit adres: dan een link sturen (daarmee kan diegene eerst een account maken)
                    raise ApiError(404, "geen_account")
                hid = self.mijn_huishouden(u)
                if app.db.huishouden_id(ander["id"]) == hid:
                    raise ApiError(400, "al_lid")
                if app.db.aantal_leden(hid) >= db_mod.MAX_LEDEN:
                    raise ApiError(400, "huishouden_vol")
                try:
                    app.db.nodig_uit(hid, uid, ander["email"])
                except ValueError as e:
                    raise ApiError(400, str(e)) from e
                return self.send(200, self.huishouden_stand(uid))
            if rest[:1] == ["uitnodigingen"] and len(rest) == 2 and method == "DELETE":
                hid = app.db.huishouden_id(uid)
                if not hid or not app.db.trek_uitnodiging_in(hid, rest[1]):
                    raise ApiError(404, "not_found")
                return self.send(200, self.huishouden_stand(uid))
            if rest == ["link"]:
                if method == "POST":
                    self.limit("uitnodigen")
                    hid = self.mijn_huishouden(u)
                    token, verloopt = app.db.maak_link(hid, uid)
                    return self.send(200, {**self.huishouden_stand(uid), "url": self.link_url(token), "verloopt": verloopt})
                if method == "DELETE":
                    hid = app.db.huishouden_id(uid)
                    if hid:
                        app.db.trek_link_in(hid)
                    return self.send(200, self.huishouden_stand(uid))
                raise ApiError(405, "method")
            if rest[:1] == ["leden"] and len(rest) == 2 and method == "DELETE":
                if rest[1] in ("ik", str(uid)):
                    app.db.verlaat_huishouden(uid)
                    return self.send(200, self.huishouden_stand(uid))
                hh = app.db.huishouden(uid)
                if not hh or not any(str(lid["id"]) == rest[1] for lid in hh["leden"]):
                    raise ApiError(404, "not_found")
                if not hh["ik_eigenaar"]:
                    raise ApiError(403, "alleen_eigenaar")
                app.db.verlaat_huishouden(int(rest[1]))
                return self.send(200, self.huishouden_stand(uid))
            raise ApiError(404, "not_found")

        def doe_mee(self, uid, hid):
            """Lid worden. Zit je al in een ander huishouden, dan moet je dat bevestigen (overstappen)."""
            mijn = app.db.huishouden_id(uid)
            if mijn and mijn != hid and not self.body().get("overstappen"):
                raise ApiError(409, "al_in_huishouden")
            try:
                app.db.word_lid(uid, hid)
            except ValueError as e:
                raise ApiError(404 if str(e) == "not_found" else 400, str(e)) from e
            return self.send(200, self.huishouden_stand(uid))

        def mijn_uitnodiging(self, method, iid):
            """Een uitnodiging die voor jou klaarstaat: accepteren (POST) of afslaan (DELETE)."""
            uid = self.need_user()["id"]
            if method == "POST":
                u = app.db.uitnodiging_voor(uid, iid)
                if not u:
                    raise ApiError(404, "uitnodiging_verlopen")
                return self.doe_mee(uid, u["huishouden_id"])
            if method == "DELETE":
                if not app.db.weiger_uitnodiging(uid, iid):
                    raise ApiError(404, "not_found")
                return self.send(200, self.huishouden_stand(uid))
            raise ApiError(405, "method")

        # ------------------------------------------------------------ deelpagina

        def share_page(self, token):
            r = app.db.shared(token) if re.fullmatch(r"[A-Za-z0-9]{4,40}", token or "") else None
            if not r:
                page = app.share_template
                page = page.replace("{{title}}", "RecipAI").replace("{{description}}", "")
                page = page.replace("{{image_meta}}", "").replace("{{url}}", html.escape(self.base_url() + "/r/" + (token or "")[:40]))
                page = page.replace("{{json}}", "null").replace("{{noscript}}", "")
                return self.send(404, page, "text/html; charset=utf-8", {"Cache-Control": "no-store"})
            esc = html.escape
            desc = (r.get("description") or "")[:300]
            img = r.get("image") or ""
            image_meta = ""
            if img:
                image_meta = (f'<meta property="og:image" content="{esc(img)}">\n'
                              f'  <meta name="twitter:card" content="summary_large_image">')
            data = json.dumps(r, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            # Zonder JavaScript zie je toch het recept.
            ns = [f"<h1>{esc(r['title'])}</h1>"]
            for g in r.get("ingredient_groups", []):
                if g.get("name"):
                    ns.append(f"<h3>{esc(g['name'])}</h3>")
                ns.append("<ul>" + "".join(f"<li>{esc(i)}</li>" for i in g["items"]) + "</ul>")
            for g in r.get("instruction_groups", []):
                if g.get("name"):
                    ns.append(f"<h3>{esc(g['name'])}</h3>")
                ns.append("<ol>" + "".join(f"<li>{esc(s)}</li>" for s in g["steps"]) + "</ol>")
            page = app.share_template
            page = page.replace("{{title}}", esc(r["title"]))
            page = page.replace("{{description}}", esc(desc))
            page = page.replace("{{image_meta}}", image_meta)
            page = page.replace("{{url}}", esc(self.base_url() + "/r/" + token))
            page = page.replace("{{noscript}}", "\n".join(ns))
            page = page.replace("{{json}}", data)
            return self.send(200, page, "text/html; charset=utf-8", {"Cache-Control": "no-cache"})

        # ------------------------------------------------------------ statische bestanden (alleen lokaal)

        def static(self, path):
            rel = os.path.normpath(path.lstrip("/")).lstrip("./")
            full = os.path.abspath(os.path.join(app.web_dir, rel))
            if not full.startswith(app.web_dir + os.sep) or os.path.isdir(full) or not os.path.exists(full):
                if "." in os.path.basename(path):
                    return self.send(404, "Niet gevonden", "text/plain; charset=utf-8")
                full = os.path.join(app.web_dir, "index.html")  # routes van de app zelf
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if full.endswith(".webmanifest"):
                ctype = "application/manifest+json"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                data = f.read()
            extra = {"Cache-Control": "no-cache"}
            if ctype.startswith("text/html"):
                extra["Content-Security-Policy"] = CSP
            return self.send(200, data, ctype, extra)

    return Handler


def serve(db_path, host, port, web_dir=None, registration=True):
    app = App(db_path, web_dir, registration)
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    print(f"RecipAI {VERSION} draait op http://{host}:{port} (AI: {'aan' if ai.enabled() else 'uit'})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
