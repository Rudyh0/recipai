"""Testsite met twee lastige pagina's (alleen voor tests):
  /controle.html  weigert een gewone aanvraag (403) met een JavaScript-controle die een cookie zet en herlaadt;
  /js.html        zet het recept pas met JavaScript op de pagina.
  python3 tests/lastige_site.py 8803
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RECEPT = open(os.path.join(os.path.dirname(__file__), "fixtures", "cookies.html"), encoding="utf-8").read()
CONTROLE = """<!doctype html><html><head><title>Just a moment...</title></head><body>Even controleren...
<script>setTimeout(function(){document.cookie='controle=ok; path=/';location.reload();}, 800);</script></body></html>"""
LD = json.dumps({"@context": "https://schema.org", "@type": "Recipe", "name": "Pannenkoeken uit JavaScript",
                 "recipeIngredient": ["250 g bloem", "3 eieren", "500 ml melk", "snufje zout"],
                 "recipeInstructions": ["Klop de bloem met de eieren en de helft van de melk glad.",
                                        "Roer de rest van de melk erdoor en bak dunne pannenkoeken."]})
JS = ("""<!doctype html><html><head><title>Laden...</title></head><body><div id="app">Laden...</div><script>
setTimeout(function(){var s=document.createElement('script');s.type='application/ld+json';s.textContent=%s;
document.head.appendChild(s);document.title='Pannenkoeken';document.getElementById('app').textContent='Pannenkoeken';},300);
</script></body></html>""" % json.dumps(LD))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/controle.html"):
            ok = "controle=ok" in (self.headers.get("Cookie") or "")
            body, status = (RECEPT, 200) if ok else (CONTROLE, 403)
        elif self.path.startswith("/js.html"):
            body, status = JS, 200
        else:
            body, status = "niet gevonden", 404
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8803), H).serve_forever()
