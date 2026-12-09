"""Browserhulp: een receptpagina openen met een echte (headless) Chromium, voor sites die een gewone
serveraanvraag weigeren of het recept pas met JavaScript op de pagina zetten.

Draait als eigen dienst (eigen systeemgebruiker zonder toegang tot de database) en luistert alleen op 127.0.0.1:

  python3 -m recipai browserhulp --poort 8821        (sleutel in RECIPAI_BROWSER_TOKEN)

De browser gedraagt zich als een gewone Chrome: geen trucs om botdetectie te misleiden en geen CAPTCHA's oplossen.
Een site die ook zo'n browser weigert, blijft dicht.

Al het verkeer van de browser loopt via een eigen poortwachter (een kleine proxy in dit proces) die alleen
publieke adressen op poort 80 en 443 toelaat: een pagina kan zo nooit iets in het eigen netwerk of op de server
zelf bereiken (ook niet via JavaScript of doorverwijzingen).
"""
import hmac
import json
import os
import queue
import re
import select
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .fetch import USER_AGENT, FetchError, _is_public, _resolve, normalise_url

MAX_HTML = 6 * 1024 * 1024
MAX_PER_VERBINDING = 40 * 1024 * 1024
LEEG_SLUITEN = 120  # seconden zonder werk: browser afsluiten (geheugen vrijgeven)
TOEGESTANE_POORTEN = (80, 443)
_UITDAGING = re.compile(r"just a moment|checking your browser|attention required|one moment|please wait|even geduld"
                        r"|ddos-guard|security check|verifying you are human|bitte warten|un instant", re.I)


def _heeft_recept(html, url):
    """Staat het recept er al (zoals RecipAI het zou uitlezen)?"""
    from .extract import extract_recipe
    try:
        return extract_recipe(html, url)[0] is not None
    except Exception:  # noqa: BLE001
        return False


# ----------------------------------------------------------------------------- poortwachter (proxy)

def _publiek_adres(host, port):
    """Geeft een publiek (ip, port) terug, of None. Lost zelf op, zodat de browser niet om de controle heen kan."""
    if not host or (port not in TOEGESTANE_POORTEN and os.environ.get("RECIPAI_DEV_ALLOW_PRIVATE") != "1"):
        return None
    try:
        addrs = _resolve(host.strip("[]"), port)
    except FetchError:
        return None
    return addrs[0][1][:2] if addrs else None


def _doorgeven(a, b, teller):
    """Stuur bytes heen en weer tot een van beide kanten sluit (of de grens bereikt is)."""
    socks = [a, b]
    try:
        while True:
            r, _, x = select.select(socks, [], socks, 60)
            if x or not r:
                return
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                teller[0] += len(data)
                if teller[0] > MAX_PER_VERBINDING:
                    return
                (b if s is a else a).sendall(data)
    except OSError:
        return


class _ProxyHandler(socketserver.StreamRequestHandler):
    timeout = 60

    def handle(self):
        try:
            regel = self.rfile.readline(8192).decode("latin-1").strip()
            koppen = []
            while True:
                k = self.rfile.readline(8192)
                if not k or k in (b"\r\n", b"\n"):
                    break
                koppen.append(k.decode("latin-1"))
            delen = regel.split(" ")
            if len(delen) != 3:
                return
            methode, doel, versie = delen
            if methode.upper() == "CONNECT":
                host, _, poort = doel.rpartition(":")
                adres = _publiek_adres(host, int(poort) if poort.isdigit() else 0)
                if not adres:
                    self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                    return
                boven = socket.create_connection(adres, timeout=15)
                self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                self.wfile.flush()
                _doorgeven(self.connection, boven, [0])
                boven.close()
                return
            u = urlsplit(doel)
            if u.scheme != "http":
                self.wfile.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
                return
            adres = _publiek_adres(u.hostname, u.port or 80)
            if not adres:
                self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return
            boven = socket.create_connection(adres, timeout=15)
            pad = (u.path or "/") + (("?" + u.query) if u.query else "")
            kop = f"{methode} {pad} HTTP/1.1\r\n" + "".join(
                k for k in koppen if not k.lower().startswith(("proxy-", "connection:", "keep-alive:"))) + "Connection: close\r\n\r\n"
            boven.sendall(kop.encode("latin-1"))
            _doorgeven(self.connection, boven, [0])
            boven.close()
        except (OSError, ValueError):
            return


class _Proxy(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_poortwachter():
    srv = _Proxy(("127.0.0.1", 0), _ProxyHandler)
    threading.Thread(target=srv.serve_forever, daemon=True, name="poortwachter").start()
    return srv


# ----------------------------------------------------------------------------- de browser zelf

class Browser:
    """Eén werkdraad met Playwright (de synchrone API is niet draadveilig); opdrachten komen via een wachtrij."""

    def __init__(self, proxy_poort):
        self.proxy_poort = proxy_poort
        self.wachtrij = queue.Queue()
        self.sandbox = None
        threading.Thread(target=self._werk, daemon=True, name="browser").start()

    def open(self, url, taal="nl", wachttijd=60):
        antwoord = queue.Queue(maxsize=1)
        self.wachtrij.put((url, taal, antwoord))
        try:
            ok, waarde = antwoord.get(timeout=wachttijd)
        except queue.Empty as e:
            raise FetchError("timeout") from e
        if not ok:
            raise waarde
        return waarde

    def _start(self, pw):
        args = ["--disable-dev-shm-usage", "--disable-gpu", "--no-first-run", "--mute-audio", "--disable-extensions",
                "--disable-background-networking", "--disable-sync", "--no-default-browser-check"]
        proxy = {"server": f"http://127.0.0.1:{self.proxy_poort}", "bypass": "<-loopback>"}
        # Eerst met de eigen zandbak van Chromium; lukt dat niet (bijv. Ubuntu 24.04 zonder user namespaces), dan
        # zonder: de dienst draait sowieso als eigen gebruiker zonder toegang tot RecipAI's gegevens.
        for sandbox in ((True, False) if self.sandbox is None else (self.sandbox,)):
            try:
                b = pw.chromium.launch(headless=True, args=args, proxy=proxy, chromium_sandbox=sandbox)
                self.sandbox = sandbox
                return b
            except Exception:  # noqa: BLE001
                if sandbox is False:
                    raise
        raise RuntimeError("browser start niet")

    def _werk(self):
        from playwright.sync_api import Error as PwError
        from playwright.sync_api import sync_playwright
        pw = browser = None
        while True:
            try:
                url, taal, antwoord = self.wachtrij.get(timeout=LEEG_SLUITEN if browser else None)
            except queue.Empty:
                try:
                    browser.close()
                    pw.stop()
                except Exception:  # noqa: BLE001
                    pass
                pw = browser = None
                continue
            try:
                if browser is None:
                    pw = sync_playwright().start()
                    browser = self._start(pw)
                antwoord.put((True, self._pagina(browser, url, taal)))
            except FetchError as e:
                antwoord.put((False, e))
            except PwError as e:
                antwoord.put((False, FetchError("timeout" if "Timeout" in str(e) else "unreachable", str(e)[:200])))
                try:  # na een vastgelopen browser: opnieuw beginnen
                    browser.close()
                    pw.stop()
                except Exception:  # noqa: BLE001
                    pass
                pw = browser = None
            except Exception as e:  # noqa: BLE001
                antwoord.put((False, FetchError("unreachable", f"{type(e).__name__}: {e}"[:200])))

    def _pagina(self, browser, url, taal):
        locale = "en-US" if taal == "en" else "nl-NL"
        ctx = browser.new_context(user_agent=USER_AGENT, locale=locale, viewport={"width": 1280, "height": 900},
                                  service_workers="block", accept_downloads=False, java_script_enabled=True)
        try:
            # Plaatjes, video en lettertypes zijn niet nodig voor het recept: niet ophalen (sneller, minder verkeer).
            ctx.route("**/*", lambda route: route.abort() if route.request.resource_type in ("image", "media", "font")
                      else route.continue_())
            page = ctx.new_page()
            antwoord = page.goto(url, wait_until="domcontentloaded", timeout=30000)
            status = antwoord.status if antwoord else 0
            # Wachten tot het recept er staat: controlepagina's sturen zichzelf door, app-sites zetten het recept
            # pas na een tijdje met JavaScript op de pagina. Hooguit ~25 seconden.
            try:
                page.wait_for_load_state("load", timeout=10000)
            except Exception:  # noqa: BLE001
                pass
            einde = time.time() + 15
            rustig_tot = None
            while time.time() < einde:
                try:
                    if _UITDAGING.search(page.title() or ""):
                        rustig_tot = None
                        page.wait_for_timeout(1000)
                        continue
                    if _heeft_recept(page.content(), page.url):
                        break
                    rustig_tot = rustig_tot or time.time() + 6  # geen receptgegevens: nog even geven
                    if time.time() > rustig_tot:
                        break
                    page.wait_for_timeout(500)
                except Exception:  # noqa: BLE001  (pagina was net aan het doorsturen)
                    page.wait_for_timeout(500)
            html = page.content()
            titel = page.title()
            if _UITDAGING.search(titel or "") or (status in (401, 403, 429, 503) and "ld+json" not in html):
                raise FetchError("blocked_by_site", f"browser: {status} {titel[:60]}")
            if len(html.encode("utf-8", "ignore")) > MAX_HTML:
                raise FetchError("too_large")
            return {"url": page.url, "html": html}
        finally:
            ctx.close()


# ----------------------------------------------------------------------------- de dienst

def maak_dienst(poort, sleutel):
    poortwachter = start_poortwachter()
    browser = Browser(poortwachter.server_address[1])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _stuur(self, status, data):
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/status":
                return self._stuur(200, {"ok": True, "sandbox": browser.sandbox})
            return self._stuur(404, {"fout": "niet_gevonden"})

        def do_POST(self):
            if self.path != "/open" or not hmac.compare_digest(self.headers.get("X-Token", ""), sleutel):
                return self._stuur(403, {"fout": "geen_toegang"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                vraag = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                url = normalise_url(vraag.get("url"))
                host = urlsplit(url).hostname
                _resolve(host, urlsplit(url).port or (443 if url.startswith("https") else 80))  # publiek adres?
                self._stuur(200, browser.open(url, vraag.get("taal") or "nl"))
            except FetchError as e:
                self._stuur(422, {"fout": e.code})
            except (ValueError, OSError):
                self._stuur(400, {"fout": "ongeldig"})

    return ThreadingHTTPServer(("127.0.0.1", poort), Handler)


def serveer(poort):
    sleutel = os.environ.get("RECIPAI_BROWSER_TOKEN", "")
    if len(sleutel) < 16:
        raise SystemExit("RECIPAI_BROWSER_TOKEN ontbreekt (minstens 16 tekens)")
    srv = maak_dienst(poort, sleutel)
    print(f"Browserhulp luistert op 127.0.0.1:{poort}", flush=True)
    srv.serve_forever()


# ----------------------------------------------------------------------------- voor de RecipAI-server

def beschikbaar():
    return bool(os.environ.get("RECIPAI_BROWSER_URL") and os.environ.get("RECIPAI_BROWSER_TOKEN"))


def open_pagina(url, taal="nl", timeout=75):
    """Vraag de browserhulp om de pagina. Geeft (eind_url, html) terug of gooit FetchError."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(os.environ["RECIPAI_BROWSER_URL"].rstrip("/") + "/open",
                                 data=json.dumps({"url": url, "taal": taal}).encode(),
                                 headers={"Content-Type": "application/json", "X-Token": os.environ["RECIPAI_BROWSER_TOKEN"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (vast, lokaal adres)
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read()).get("fout") or "unreachable"
        except ValueError:
            code = "unreachable"
        raise FetchError(code if code in ("blocked_by_site", "timeout", "too_large", "unreachable", "blocked_host",
                                          "invalid_url") else "unreachable") from e
    except (OSError, ValueError) as e:
        raise FetchError("unreachable", f"browserhulp: {e}") from e
    return data["url"], data["html"]
