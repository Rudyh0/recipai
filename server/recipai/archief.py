"""Een bewaarde kopie van een receptpagina uit het Internet Archive (web.archive.org).

Voor sites die RecipAI niet binnenlaten, ook niet via de browserhulp. RecipAI bezoekt de site dan niet: het leest de
kopie die het archief al heeft. Alleen het adres van de pagina gaat naar archive.org. Uitzetten: RECIPAI_ARCHIEF=uit.
"""
import json
import os
import re
import time
from urllib.parse import quote

from .fetch import FetchError, fetch_html


def aan():
    return os.environ.get("RECIPAI_ARCHIEF", "aan").lower() not in ("uit", "0", "nee", "off")


def _basis():
    return os.environ.get("RECIPAI_ARCHIEF_BASIS", "https://web.archive.org").rstrip("/")


def _api():
    return os.environ.get("RECIPAI_ARCHIEF_API", "https://archive.org/wayback/available").rstrip("/")


def _varianten(url):
    """Het adres zoals gegeven, en zonder vraagteken-deel en met/zonder slash aan het eind."""
    uit = [url]
    zonder = re.sub(r"[?#].*$", "", url)
    for v in (zonder, zonder.rstrip("/") if zonder.endswith("/") else zonder + "/"):
        if v not in uit:
            uit.append(v)
    return uit


def zoek(url, timeout=12):
    """De tijdstempel (JJJJMMDDuummss) van de nieuwste bruikbare kopie, of None."""
    for variant in _varianten(url)[:2]:
        try:
            _, tekst = fetch_html(f"{_api()}?url={quote(variant, safe='')}", soort="json", timeout=timeout)
            snap = (json.loads(tekst).get("archived_snapshots") or {}).get("closest") or {}
        except (FetchError, ValueError, AttributeError):
            continue
        ts = str(snap.get("timestamp") or "")
        if snap.get("available") and str(snap.get("status") or "200") == "200" and re.fullmatch(r"\d{14}", ts):
            return ts, variant
    return None


def haal(url, deadline=None):
    """Haal de bewaarde pagina op. Geeft (html, tijdstempel, archief_url) of gooit FetchError("not_archived")."""
    def rest(standaard):
        return max(3, min(standaard, deadline - time.time())) if deadline else standaard
    gevonden = zoek(url, timeout=rest(12))
    pogingen = [gevonden] if gevonden else []
    # Zonder antwoord van de zoekdienst: het archief zelf vragen naar de nieuwste kopie (het stuurt door).
    pogingen.append(("2", url))
    for ts, variant in pogingen:
        if deadline and time.time() > deadline - 3:
            break
        try:
            eind, html = fetch_html(f"{_basis()}/web/{ts}id_/{variant}", timeout=rest(20))
        except FetchError:
            continue
        m = re.search(r"/web/(\d{14})", eind)
        ts = m.group(1) if m else ts
        if len(html) < 500 or not re.fullmatch(r"\d{14}", ts):
            continue
        return html, ts, f"{_basis()}/web/{ts}/{variant}"
    raise FetchError("not_archived")


def datum(ts):
    """20250312104500 -> 2025-03-12"""
    return f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if ts and len(ts) >= 8 else ""
