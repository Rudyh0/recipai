"""Tests voor de browserhulp: de poortwachter (alleen publieke adressen) en, als Playwright er is, de browser zelf
op een testsite met een JavaScript-controle en een pagina die het recept pas met JavaScript toont."""
import os
import socket
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from recipai import browserhulp as B  # noqa: E402
from recipai.extract import extract_recipe  # noqa: E402
from recipai.fetch import FetchError  # noqa: E402

try:
    import playwright.sync_api  # noqa: F401
    PLAYWRIGHT = True
except ImportError:
    PLAYWRIGHT = False
if os.environ.get("RECIPAI_BROWSERHULP_VERPLICHT") == "1" and not PLAYWRIGHT:
    raise RuntimeError("De browserhulp moet hier getest worden, maar Playwright ontbreekt.")


def vraag(poort, tekst):
    s = socket.create_connection(("127.0.0.1", poort), timeout=10)
    s.sendall(tekst.encode())
    antwoord = s.recv(200).decode("latin-1")
    s.close()
    return antwoord.split("\r\n")[0]


class Poortwachter(unittest.TestCase):
    def setUp(self):
        os.environ.pop("RECIPAI_DEV_ALLOW_PRIVATE", None)
        self.srv = B.start_poortwachter()
        self.poort = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_eigen_netwerk_dicht(self):
        for regel in ("CONNECT 127.0.0.1:443 HTTP/1.1\r\n\r\n", "CONNECT 10.0.0.1:443 HTTP/1.1\r\n\r\n",
                      "CONNECT 169.254.169.254:80 HTTP/1.1\r\n\r\n", "CONNECT [::1]:443 HTTP/1.1\r\n\r\n",
                      "GET http://127.0.0.1:8820/api/status HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
                      "GET http://localhost/ HTTP/1.1\r\nHost: localhost\r\n\r\n"):
            self.assertIn("403", vraag(self.poort, regel), regel)

    def test_alleen_webpoorten(self):
        self.assertIn("403", vraag(self.poort, "CONNECT 1.1.1.1:22 HTTP/1.1\r\n\r\n"))
        self.assertIn("400", vraag(self.poort, "GET ftp://example.com/ HTTP/1.1\r\n\r\n"))

    def test_beschikbaar(self):
        oud = {k: os.environ.pop(k, None) for k in ("RECIPAI_BROWSER_URL", "RECIPAI_BROWSER_TOKEN")}
        try:
            self.assertFalse(B.beschikbaar())
        finally:
            os.environ.update({k: v for k, v in oud.items() if v})


@unittest.skipUnless(PLAYWRIGHT, "Playwright ontbreekt")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import lastige_site
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0), lastige_site.H)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.basis = f"http://127.0.0.1:{cls.site.server_address[1]}"
        cls.proxy = B.start_poortwachter()
        cls.browser = B.Browser(cls.proxy.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.site.shutdown()
        cls.proxy.shutdown()

    def tearDown(self):
        os.environ.pop("RECIPAI_DEV_ALLOW_PRIVATE", None)

    def test_javascript_controle(self):
        os.environ["RECIPAI_DEV_ALLOW_PRIVATE"] = "1"  # de testsite draait op de eigen machine
        uit = self.browser.open(self.basis + "/controle.html")
        r, _, _ = extract_recipe(uit["html"], uit["url"])
        self.assertEqual(r["title"], "The Best Chewy Chocolate Chip Cookies")

    def test_recept_pas_met_javascript(self):
        os.environ["RECIPAI_DEV_ALLOW_PRIVATE"] = "1"
        uit = self.browser.open(self.basis + "/js.html")
        r, _, _ = extract_recipe(uit["html"], uit["url"])
        self.assertEqual(r["title"], "Pannenkoeken uit JavaScript")
        self.assertEqual(len(r["ingredient_groups"][0]["items"]), 4)

    def test_browser_kan_niet_naar_binnen(self):
        # Zonder testvlag: ook als de browser zelf een adres op de server opent, houdt de poortwachter hem tegen.
        with self.assertRaises(FetchError):
            self.browser.open(self.basis + "/js.html")


if __name__ == "__main__":
    unittest.main()
