"""Veilig een webpagina ophalen.

De server haalt pagina's op voor bezoekers. Daarom mag hij nooit iets binnen
het eigen netwerk bereiken (localhost, 10.x, 192.168.x, cloud-metadata, ...).
We lossen de naam zelf op, controleren elk adres en verbinden daarna met precies
dat adres. Doorverwijzingen volgen we zelf, en controleren we opnieuw.
"""

import gzip
import http.client
import ipaddress
import os
import re
import socket
import ssl
import zlib
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 6 * 1024 * 1024
TIMEOUT = 15
MAX_REDIRECTS = 6

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class FetchError(Exception):
    """Fout bij ophalen. `code` is een vaste sleutel die de frontend vertaalt."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def normalise_url(raw):
    """Maak van wat iemand plakt een nette URL, of gooi FetchError('invalid_url')."""
    s = (raw or "").strip()
    # Soms plakt iemand een hele zin met een link erin (bijv. vanuit "delen" op een telefoon).
    m = re.search(r"https?://\S+", s)
    if m:
        s = m.group(0).rstrip(").,;'\"»>")
    elif s and "://" not in s and "." in s and " " not in s:
        s = "https://" + s
    try:
        parts = urlsplit(s)
    except ValueError as e:
        raise FetchError("invalid_url") from e
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("invalid_url")
    if parts.username or parts.password:
        raise FetchError("invalid_url")
    if len(s) > 2048:
        raise FetchError("invalid_url")
    return s


def _is_public(ip):
    if os.environ.get("RECIPAI_DEV_ALLOW_PRIVATE") == "1":  # alleen voor lokaal testen
        return True
    addr = ipaddress.ip_address(ip)
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast and not addr.is_reserved


def _resolve(host, port):
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError("unreachable", f"DNS: {host}") from e
    addrs = []
    for family, _, _, _, sockaddr in infos:
        ip = sockaddr[0]
        if not _is_public(ip):
            raise FetchError("blocked_host", host)
        addrs.append((family, sockaddr))
    if not addrs:
        raise FetchError("unreachable", host)
    # IPv4 eerst: werkt op meer servers.
    addrs.sort(key=lambda a: 0 if a[0] == socket.AF_INET else 1)
    return addrs


def _connect(addrs, timeout):
    last = None
    for family, sockaddr in addrs:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect(sockaddr)
            return sock
        except OSError as e:
            sock.close()
            last = e
    raise FetchError("unreachable", str(last))


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, addrs, timeout):
        super().__init__(host, port, timeout=timeout)
        self._addrs = addrs

    def connect(self):
        self.sock = _connect(self._addrs, self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, port, addrs, timeout):
        ctx = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=ctx)
        self._addrs = addrs
        self._ctx = ctx

    def connect(self):
        raw = _connect(self._addrs, self.timeout)
        self.sock = self._ctx.wrap_socket(raw, server_hostname=self.host)


def _decode_body(body, encoding):
    encoding = (encoding or "").lower()
    try:
        if "gzip" in encoding:
            return gzip.decompress(body)
        if "deflate" in encoding:
            try:
                return zlib.decompress(body)
            except zlib.error:
                return zlib.decompress(body, -zlib.MAX_WBITS)
    except (OSError, zlib.error, EOFError):
        pass
    return body


def _charset(content_type, body):
    m = re.search(r"charset=[\"']?([\w.:-]+)", content_type or "", re.I)
    if m:
        return m.group(1)
    head = body[:4096].decode("ascii", "replace")
    m = re.search(r"<meta[^>]+charset=[\"']?([\w.:-]+)", head, re.I)
    if m:
        return m.group(1)
    return "utf-8"


def fetch_html(url, accept_language="nl-NL,nl;q=0.9,en;q=0.8", soort="html", timeout=TIMEOUT, user_agent=None):
    """Haal een HTML-pagina op (of met soort="json" een JSON-antwoord). Geeft (eind_url, tekst) terug."""
    url = normalise_url(url)
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        https = parts.scheme == "https"
        port = parts.port or (443 if https else 80)
        addrs = _resolve(parts.hostname, port)
        cls = _PinnedHTTPS if https else _PinnedHTTP
        conn = cls(parts.hostname, port, addrs, timeout)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        headers = {
            "User-Agent": user_agent or USER_AGENT,
            "Accept": "application/json" if soort == "json" else "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": accept_language,
            "Accept-Encoding": "gzip, deflate",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Connection": "close",
        }
        try:
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location")
                resp.close()
                conn.close()
                if not loc:
                    raise FetchError("http_error", str(resp.status))
                url = normalise_url(urljoin(url, loc))
                continue
            body = resp.read(MAX_BYTES + 1)
            status = resp.status
            ctype = resp.getheader("Content-Type", "")
            cenc = resp.getheader("Content-Encoding", "")
            opnieuw_na = resp.getheader("Retry-After", "")
        except FetchError:
            raise
        except (socket.timeout, TimeoutError) as e:
            raise FetchError("timeout") from e
        except ssl.SSLError as e:
            raise FetchError("unreachable", f"TLS: {e}") from e
        except (OSError, http.client.HTTPException) as e:
            raise FetchError("unreachable", str(e)) from e
        finally:
            conn.close()

        if len(body) > MAX_BYTES:
            raise FetchError("too_large")
        body = _decode_body(body, cenc)
        if status in (401, 403, 429, 503):
            fout = FetchError("blocked_by_site", str(status))
            fout.retry_after = opnieuw_na  # hoe lang de site (of het archief) wil dat we wachten
            raise fout
        if status == 404 or status == 410:
            raise FetchError("not_found")
        if status >= 400:
            raise FetchError("http_error", str(status))
        if ctype and not re.search(r"json|javascript" if soort == "json" else r"html|xml|text/plain", ctype, re.I):
            raise FetchError("not_html", ctype)
        text = body.decode(_charset(ctype, body), "replace")
        return url, text
    raise FetchError("http_error", "te veel doorverwijzingen")


def fetch_json_api(url, payload, headers, timeout=60):
    """POST naar een vaste API (voor de AI-terugval). Geen SSRF-controle nodig: het adres staat in de config."""
    import json
    import urllib.request

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (vast adres uit config)
        return json.loads(resp.read().decode("utf-8"))
