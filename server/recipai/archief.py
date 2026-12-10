"""Een bewaarde kopie van een receptpagina uit het Internet Archive (web.archive.org).

Voor sites die RecipAI niet binnenlaten, ook niet via de browserhulp. RecipAI bezoekt de site dan niet: het leest de
kopie die het archief al heeft. Alleen het adres van de pagina gaat naar web.archive.org. Uitzetten: RECIPAI_ARCHIEF=uit.
"""
import json
import os
import re
import threading
import time
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from . import VERSION
from .fetch import FetchError, fetch_html

# Bij het archief zeggen we gewoon wie we zijn (het archief vraagt daarom; en het scheelt geweigerd worden).
UA = f"RecipAI/{VERSION} (eigen receptenapp; https://github.com/Rudyh0/recipai)"


# Zegt het archief "te veel aanvragen" (429), dan laten we het een tijdje met rust: wie dan blijft aandringen, wordt
# een uur of langer geweerd. Zo lang als het archief zelf vraagt (Retry-After), anders een kwartier. In die tijd wijst de
# app de kopie zelf aan (die opent je eigen browser wel). En nooit een salvo: tussen twee aanvragen zit even tijd, en
# meestal is één aanvraag genoeg (het archief stuurt zelf door naar de nieuwste kopie).
RUST = 15 * 60
MAX_RUST = 2 * 3600
MIN_TUSSENTIJD = 1.5  # seconden tussen twee aanvragen bij het archief
_rust_tot = 0.0
_laatste = 0.0
_slot = threading.Lock()
# Weert het archief ons steeds weer (de eerste aanvraag na de rust krijgt opnieuw 429), dan duurt de rust steeds
# langer (een kwartier, half uur, uur, twee uur) en zegt de app sinds wanneer: zo'n weigering duurt soms uren.
_geweigerd_sinds = 0.0
_keer = 0


def druk():
    """Houdt RecipAI het archief nu even met rust (na een 429)?"""
    return time.time() < _rust_tot


def wachttijd():
    """Hoeveel seconden RecipAI het archief nog met rust laat (0: het mag weer)."""
    return max(0, int(_rust_tot - time.time() + 0.999))


def geweigerd_sinds():
    """Sinds wanneer (tijdstempel) het archief ons achter elkaar weert, of 0."""
    return _geweigerd_sinds


def _rust_voor(e, keer):
    """Hoe lang rust na de zoveelste 429 op rij: wat het archief zelf vraagt (Retry-After, in seconden of als datum);
    anders een kwartier, en bij elke volgende weigering het dubbele. Altijd tussen een minuut en twee uur."""
    sec = _rust_na(e, standaard=None)
    if sec is None:
        sec = RUST * 2 ** max(0, keer - 1)
    return min(max(sec, 60), MAX_RUST)


def _rust_na(e, standaard=RUST):
    """Wat het archief zelf vraagt (Retry-After, in seconden of als datum), anders standaard; tussen een minuut en
    twee uur (standaard None blijft None)."""
    waarde = str(getattr(e, "retry_after", "") or "").strip()
    sec = None
    if waarde.isdigit():
        sec = int(waarde)
    elif waarde:
        try:
            sec = int(parsedate_to_datetime(waarde).timestamp() - time.time())
        except (TypeError, ValueError, IndexError, OverflowError):
            sec = None
    if sec is None:
        sec = standaard
    return None if sec is None else min(max(sec, 60), MAX_RUST)


def _haal(url, **kw):
    """Eén aanvraag bij het archief. Bij 503 één keer kort wachten en opnieuw; bij 429 meteen stoppen en rust houden."""
    global _rust_tot, _laatste, _geweigerd_sinds, _keer
    if druk():
        raise FetchError("archief_druk")
    for poging in range(2):
        with _slot:  # geen salvo's, ook niet als twee mensen tegelijk iets uit het archief halen
            wacht = _laatste + MIN_TUSSENTIJD - time.time()
            if wacht > 0:
                time.sleep(wacht)
            _laatste = time.time()
        try:
            uit = fetch_html(url, user_agent=UA, **kw)
            _geweigerd_sinds, _keer = 0.0, 0  # het archief laat ons weer toe
            return uit
        except FetchError as e:
            status = str(getattr(e, "detail", ""))
            if e.code == "blocked_by_site" and status == "429":
                _keer += 1
                _geweigerd_sinds = _geweigerd_sinds or time.time()
                _rust_tot = time.time() + _rust_voor(e, _keer)
                raise FetchError("archief_druk", "429") from e
            if poging == 0 and e.code == "blocked_by_site" and status == "503":
                time.sleep(4)
                continue
            raise
    raise FetchError("not_archived")


def aan():
    return os.environ.get("RECIPAI_ARCHIEF", "aan").lower() not in ("uit", "0", "nee", "off")


def _basis():
    return os.environ.get("RECIPAI_ARCHIEF_BASIS", "https://web.archive.org").rstrip("/")


def _cdx():
    return _basis() + "/cdx/search/cdx"


def _varianten(url):
    """Het adres zoals gegeven, en zonder vraagteken-deel en met/zonder slash aan het eind."""
    uit = [url]
    zonder = re.sub(r"[?#].*$", "", url)
    for v in (zonder, zonder.rstrip("/") if zonder.endswith("/") else zonder + "/"):
        if v not in uit:
            uit.append(v)
    return uit


def _fout(waar, e):
    haal.fouten.append(f"{waar}: {getattr(e, 'code', '')} {getattr(e, 'detail', '') or e}".strip())


def _nieuwste_goede(variant, timeout):
    """De tijdstempel van de nieuwste kopie die goed was (status 200) volgens de lijst van het archief, of None."""
    try:
        _, tekst = _haal(f"{_cdx()}?url={quote(variant, safe='')}&output=json&fl=timestamp,statuscode"
                         "&filter=statuscode:200&limit=-3", soort="json", timeout=timeout)
        rijen = [r for r in json.loads(tekst or "[]")[1:] if isinstance(r, list) and r and re.fullmatch(r"\d{14}", str(r[0]))]
    except FetchError as e:
        if e.code == "archief_druk":
            raise
        _fout("cdx", e)
        return None
    except (ValueError, TypeError) as e:
        _fout("cdx", e)
        return None
    return str(max(rijen)[0]) if rijen else None


def haal(url, deadline=None, controle=None):
    """Haal de bewaarde pagina op. Geeft (html, tijdstempel, archief_url) of gooit FetchError:
    "not_archived" (geen bruikbare kopie) of "archief_druk" (het archief weert ons even; detail = adres van de kopie,
    zodat je hem in je eigen browser kunt openen).
    Eerst het archief zelf om de nieuwste kopie vragen (één aanvraag; het stuurt door). Is die er niet, of is het geen
    goede pagina (controle(html) zegt nee, bijv. geen recept), dan de nieuwste kopie die goed was volgens de lijst."""
    def rest(standaard):
        return max(3, min(standaard, deadline - time.time())) if deadline else standaard
    haal.fouten = []
    if druk():
        raise FetchError("archief_druk", f"{_basis()}/web/2/{url}")
    gezien = set()

    def probeer(ts, variant):
        try:
            eind, html = _haal(f"{_basis()}/web/{ts}id_/{variant}", timeout=rest(30))  # het archief is soms traag
        except FetchError as e:
            _fout(f"kopie {ts}", e)
            if e.code == "archief_druk":
                raise FetchError("archief_druk", f"{_basis()}/web/{ts}/{variant}") from e
            return None
        m = re.search(r"/web/(\d{14})", eind)
        echt = m.group(1) if m else ts
        gezien.add(echt)
        if len(html) < 500 or not re.fullmatch(r"\d{14}", echt):
            _fout(f"kopie {echt}", "te kort")
            return None
        if controle is not None and not controle(html):
            _fout(f"kopie {echt}", "niet bruikbaar")
            return None
        return html, echt, f"{_basis()}/web/{echt}/{variant}"

    uit = probeer("2", url)
    if uit:
        return uit
    for variant in _varianten(url)[:2]:
        if deadline and time.time() > deadline - 5:
            break
        try:
            ts = _nieuwste_goede(variant, timeout=rest(12))
        except FetchError as e:
            raise FetchError("archief_druk", f"{_basis()}/web/2/{url}") from e
        if ts and ts not in gezien:
            uit = probeer(ts, variant)
            if uit:
                return uit
    raise FetchError("not_archived")


haal.fouten = []


def origineel(url):
    """https://web.archive.org/web/20250312104500/https://site.nl/recept -> (https://site.nl/recept, 20250312104500)"""
    m = re.match(r"^https?://web\.archive\.org/web/(\d{14})[a-z_]*/(https?://.+)$", url or "")
    return (m.group(2), m.group(1)) if m else (None, None)


def datum(ts):
    """20250312104500 -> 2025-03-12"""
    return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if ts and len(ts) >= 8 else ""
