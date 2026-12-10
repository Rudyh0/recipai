"""Controles op install.sh die snel kunnen, zonder een echte server (dat doet het lab op GitHub).

    cd server && python3 -m unittest tests/test_installer.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from recipai import web

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INSTALL = os.path.join(REPO, "install.sh")


def updatescript(sh):
    """Het script recipai-update zoals install.sh het neerzet (en zoals het zichzelf bijwerkt)."""
    regels = sh.split("\n")
    begin = regels.index("cat > \"$UPDATE_BIN\" <<'UPDATE_SCRIPT'")
    eind = regels.index("UPDATE_SCRIPT", begin + 1)
    return "\n".join(regels[begin + 1:eind]) + "\n"


class Installer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(INSTALL, encoding="utf-8") as f:
            cls.sh = f.read()

    def test_csp_gelijk_aan_de_server(self):
        # De tests draaien de website via de eigen server; die moet dezelfde regels meesturen als nginx.
        m = re.search(r'add_header Content-Security-Policy \\"(.*?)\\" always;', self.sh)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), web.CSP)

    def test_drempel_taalmodel_gelijk_aan_de_manifest(self):
        """De installer vraagt naar het taalmodel vanaf wat het kleinste model nodig heeft (voordat de code er is)."""
        from recipai import taalmodel
        auto = [m for m in taalmodel.manifest()["modellen"] if m.get("auto", True)]
        geheugen = int(re.search(r"^TM_MIN_GEHEUGEN=(\d+)$", self.sh, re.M).group(1))
        kernen = int(re.search(r"^TM_MIN_KERNEN=(\d+)$", self.sh, re.M).group(1))
        self.assertEqual(geheugen, min(m["min_geheugen_mb"] for m in auto))
        self.assertEqual(kernen, min(m.get("min_kernen", 1) for m in auto))

    def keuze_taalmodel(self, geheugen, kernen, taalmodel="", arg="", cfg=None, gevraagd=None, antwoord="j"):
        """Draai het stuk van de installer dat beslist over het taalmodel, met nep-hulpjes. Geeft (TAALMODEL, GEVRAAGD)."""
        regels = self.sh.split("\n")
        begin = next(i for i, r in enumerate(regels) if r.startswith('KERNEN="$(nproc'))
        eind = next(i for i, r in enumerate(regels) if r.startswith('if [ "$TAALMODEL" = "uit" ]; then ok "Taalmodel'))
        stuk = "\n".join(regels[begin:eind]).replace('KERNEN="$(nproc 2>/dev/null || echo 1)"', f"KERNEN={kernen}")
        env = {"PATH": os.environ["PATH"], "GEHEUGEN_MB": str(geheugen), "VERTALEN": "ja", "TAALMODEL": taalmodel,
               "TAALMODEL_ARG": arg, "TAALMODEL_GEVRAAGD": "", "ALLES_JA": "0", "HEEFT_TTY": "1", "ANTWOORD": antwoord}
        if cfg is not None:
            env["CFG_TAALMODEL"] = cfg
        if gevraagd is not None:
            env["CFG_TAALMODEL_GEVRAAGD"] = gevraagd
        script = ("set -euo pipefail\ninfo() { :; }\nlet_op() { :; }\n"
                  'ja_nee() { echo GEVRAAGD >&2; [ "$ANTWOORD" = j ]; }\n' + stuk +
                  '\necho "$TAALMODEL|${TAALMODEL_GEVRAAGD:-}"\n')
        r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return tuple(r.stdout.strip().split("|")) + ("GEVRAAGD" in r.stderr,)

    def test_wanneer_het_taalmodel_erbij_komt(self):
        k = self.keuze_taalmodel
        self.assertEqual(k(7800, 2), ("auto", "1", True))            # een gewone server (8 GB): nu wel gevraagd
        self.assertEqual(k(7800, 2, antwoord="n"), ("uit", "1", True))
        self.assertEqual(k(6000, 4), ("uit", "", False))             # te weinig geheugen: niet gevraagd
        self.assertEqual(k(16000, 1), ("uit", "", False))            # één kern
        self.assertEqual(k(16000, 8, arg="uit", taalmodel="uit"), ("uit", "1", False))  # zelf uitgezet met een optie
        # Opnieuw installeren: stond hij vanzelf uit omdat er toen niets paste (onder 16 GB), dan nu opnieuw vragen
        self.assertEqual(k(7800, 4, taalmodel="uit", cfg="uit"), ("auto", "1", True))
        # ... maar niet als je toen al gevraagd bent (of genoeg had en zelf nee zei)
        self.assertEqual(k(7800, 4, taalmodel="uit", cfg="uit", gevraagd="1"), ("uit", "", False))
        self.assertEqual(k(16000, 4, taalmodel="uit", cfg="uit"), ("uit", "", False))
        self.assertEqual(k(7800, 4, taalmodel="auto", cfg="auto"), ("auto", "", False))  # stond al aan: blijft zo

    def test_taalmodel_zuinig_met_geheugen(self):
        regel = next(r for r in self.sh.split("\n") if "llama-server --model" in r)
        self.assertIn("$LLAMA_ZUINIG", regel)
        self.assertIn('LLAMA_ZUINIG="--cache-ram 0"', self.sh)
        self.assertIn('LLAMA_ZUINIG="$LLAMA_ZUINIG --no-repack"', self.sh)

    def test_ander_model_eerst_de_dienst_stil(self):
        """Wisselt het model (bijv. van Gemma 3 naar Gemma 4), dan staat de dienst stil voordat het nieuwe binnenkomt."""
        stop = self.sh.index('systemctl stop "$NAAM-taalmodel.service"')
        haal = self.sh.index('python3 -m recipai taalmodel --haal "$TAALMODEL_NAAM"')
        self.assertLess(stop, haal)
        self.assertIn('[ "$CFG_TAALMODEL_NAAM" != "$TAALMODEL_NAAM" ]', self.sh[stop - 300:stop])

    def test_versie_voor_de_app(self):
        """Na het neerzetten van de website staat er een versie.json (en rsync --delete haalt hem niet weg)."""
        update = self.sh[self.sh.index("cat > \"$UPDATE_BIN\" <<'UPDATE_SCRIPT'"):self.sh.index("\nUPDATE_SCRIPT\n")]
        rsync = update.index('rsync -a --delete --exclude versie.json --chmod=D755,F644 "$BRON/web/" "$WEB/"')
        schrijf = update.index('mv -f "$WEB/versie.json.nieuw" "$WEB/versie.json"')
        self.assertLess(rsync, schrijf)
        self.assertIn('git -C "$BRON" rev-parse --short=12 HEAD', update[rsync:schrijf])

    def test_updatescript_is_geldig(self):
        script = updatescript(self.sh)
        self.assertTrue(script.startswith("#!/usr/bin/env bash\n"))
        subprocess.run(["bash", "-n"], input=script.encode(), check=True)
        # zichzelf bijwerken gebeurt vóór de rest, en daarna draait meteen de nieuwe versie
        self.assertLess(script.index("RECIPAI_UPDATE_OPNIEUW"), script.index("rsync -a --delete"))
        self.assertIn('exec env RECIPAI_UPDATE_OPNIEUW=1 "$ZELF" --forceer', script)

    @unittest.skipUnless(shutil.which("awk") and shutil.which("bash"), "awk en bash nodig")
    def test_nginx_bijwerken_geeft_hetzelfde_als_de_installer(self):
        """Een site van vóór update 2 (zonder /api/bestand) wordt door recipai-update hetzelfde als een nieuwe."""
        functies = "\n".join(re.findall(r"^(?:proxy_regels|schrijf_site)\(\) \{.*?^\}", self.sh, re.M | re.S))
        self.assertIn("schrijf_site()", functies)
        script = updatescript(self.sh)
        awk = re.search(r"^  awk '\n(.*?)^  ' \"\$SITE\.voor-bestand\" > \"\$SITE\"$", script, re.M | re.S)
        self.assertIsNotNone(awk)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "functies.sh"), "w", encoding="utf-8") as f:
                f.write(functies)
            with open(os.path.join(d, "patch.awk"), "w", encoding="utf-8") as f:
                f.write(awk.group(1))
            site = os.path.join(d, "site")
            subprocess.run(["bash", "-c", """set -euo pipefail
                . "$1/functies.sh"
                versie_minstens() { return 0; }
                ln() { :; }
                NAAM=recipai DOMEIN=recipai.test ACME_DIR=/var/www/acme CLOUDFLARE=nee HEEFT_IPV6=1
                NGINX_VERSIE=1.24.0 WEB_DIR=/var/www/recipai API_POORT=8820 NGINX_SITE="$2"
                schrijf_site /etc/ssl/a.crt /etc/ssl/a.key""", "-", d, site], check=True)
            with open(site, encoding="utf-8") as f:
                nieuw = f.read()
            self.assertIn("location = /api/bestand {", nieuw)
            # zoals het lab: het blok eruit, alsof de server nog van vóór update 2 is
            oud = re.sub(r"\n    # Foto's van een kookboek[^\n]*\n    location = /api/bestand \{\n.*?\n    \}\n", "\n",
                         nieuw, flags=re.S)
            self.assertNotIn("/api/bestand", oud)
            with open(site, "w", encoding="utf-8") as f:
                f.write(oud)
            gepatcht = subprocess.run(["awk", "-f", os.path.join(d, "patch.awk"), site], check=True,
                                      capture_output=True, text=True).stdout

        def kaal(s):  # zonder lege regels en commentaar
            return [r for r in s.split("\n") if r.strip() and not r.strip().startswith("#")]
        self.assertEqual(kaal(gepatcht), kaal(nieuw))


if __name__ == "__main__":
    unittest.main()
