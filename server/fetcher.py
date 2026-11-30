"""Resilient pricing page fetcher, HTML cleaner, content hasher, and Wayback Machine client."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import http.client
import ipaddress
import socket
import hashlib
from html.parser import HTMLParser
import json
import re
import ssl
import zlib
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "path",
    "iframe",
    "canvas",
    "video",
    "audio",
    "template",
    "head",
}

BLOCK_TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "div",
    "section",
    "article",
    "li",
    "tr",
    "td",
    "th",
    "dt",
    "dd",
    "header",
    "main",
    "aside",
    "blockquote",
    "br",
    "hr",
}

PRICING_SIGNAL_RE = re.compile(
    r"(\$\s?\d+|USD|EUR|€|£|/mo\b|/month|/user|/seat|per\s+month|per\s+seat|per\s+user|"
    r"\bfree\b|\bpro\b|\bteam\b|\benterprise\b|\bbusiness\b|\bcredits?\b|\bbilled\s+annually\b)",
    re.IGNORECASE,
)


class _PricingHTMLCleaner(HTMLParser):
    """Extracts readable pricing copy while preserving structural line breaks and headings."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title = ""
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = True
        if t in SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "h4"):
            self._chunks.append("\n\n## ")
        elif t in ("li",):
            self._chunks.append("\n- ")
        elif t in ("td", "th"):
            self._chunks.append(" | ")
        elif t in BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t in SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "h4", "tr", "p", "section", "article"):
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self._skip_depth > 0:
            return
        text = re.sub(r"\s+", " ", data)
        if text.strip():
            self._chunks.append(text)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines: list[str] = []
        seen_recent: list[str] = []
        for line in raw.splitlines():
            clean = re.sub(r"\s+", " ", line).strip()
            clean = re.sub(r"^(\|\s*)+", "", clean).strip()
            clean = re.sub(r"(\s*\|)+$", "", clean).strip()
            if not clean or clean in ("##", "-", "|"):
                continue
            # Deduplicate exact consecutive repeats common in responsive mobile/desktop tables
            if seen_recent and clean == seen_recent[-1]:
                continue
            lines.append(clean)
            seen_recent.append(clean)
            if len(seen_recent) > 4:
                seen_recent.pop(0)
        return "\n".join(lines)


def clean_html_to_pricing_text(html: str, max_chars: int = 24000) -> tuple[str, str]:
    """Convert raw HTML to clean pricing text and page title."""
    parser = _PricingHTMLCleaner()
    parser.feed(html)
    parser.close()
    text = parser.get_text()
    title = re.sub(r"\s+", " ", parser.title).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[truncated]"
    return title, text


def compute_content_hash(text: str) -> str:
    """Compute a normalized SHA-256 digest resilient to whitespace/punctuation churn."""
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:20]


def pricing_signal_score(text: str) -> int:
    """Estimate how likely extracted text contains real pricing details."""
    if not text:
        return 0
    return len(PRICING_SIGNAL_RE.findall(text))


def public_target(url: str):
    parsed = urlparse(url)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username
            or parsed.password or parsed.port not in (None, 80, 443)):
        raise ValueError("請使用公開的 HTTP 或 HTTPS 定價頁網址")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    # Some local split-DNS proxies synthesize addresses from the benchmarking range.
    # Resolve that specific case independently, then still pin and verify the destination.
    benchmark = ipaddress.ip_network("198.18.0.0/15")
    if addresses and all(ipaddress.ip_address(row[4][0]) in benchmark for row in addresses):
        resolver = "https://cloudflare-dns.com/dns-query?" + urlencode({"name": parsed.hostname, "type": "A"})
        with urlopen(Request(resolver, headers={"Accept": "application/dns-json"}), timeout=7) as result:
            answers = json.loads(result.read(65_536)).get("Answer", [])
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (str(ipaddress.IPv4Address(rr["data"])), port))
                     for rr in answers if rr.get("type") == 1]
    if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global
                            or ipaddress.ip_address(row[4][0]).is_multicast for row in addresses):
        raise ValueError("只支援公開網際網路定價頁")
    return parsed, addresses


def fetch_url(url: str, timeout: int = 18) -> dict[str, Any]:
    """Connect only to examined public addresses, including at every redirect."""
    final_url = url
    for _ in range(6):
        parsed, addresses = public_target(final_url)
        sock = None
        for family, kind, proto, _, addr in addresses:
            candidate = socket.socket(family, kind, proto)
            candidate.settimeout(timeout)
            try:
                candidate.connect(addr)
            except OSError:
                candidate.close()
                continue
            sock = candidate
            break
        if sock is None:
            raise ValueError("無法連線至公開頁面，可改用文字貼上")
        conn = http.client.HTTPConnection(parsed.hostname, timeout=timeout)
        try:
            if parsed.scheme == "https":
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parsed.hostname)
            conn.sock = sock
            target = parsed.path or "/"
            if parsed.query:
                target += "?" + parsed.query
            conn.request("GET", target, headers={
                "Host": parsed.netloc, "User-Agent": USER_AGENT, "Accept-Encoding": "identity",
                "Accept": "text/html,text/plain,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9",
            })
            resp = conn.getresponse()
            status = resp.status
            if status in {301, 302, 303, 307, 308}:
                location = resp.getheader("Location")
                if not location:
                    raise ValueError("重新導向缺少目的網址")
                final_url = urljoin(final_url, location)
                continue
            if status != 200:
                raise ValueError(f"定價頁回應 HTTP {status}，可改用文字貼上")
            ctype = resp.getheader("Content-Type", "").lower()
            if not any(t in ctype for t in ("text/plain", "text/html", "application/xhtml+xml")):
                raise ValueError("來源未回傳 HTML 或純文字定價頁")
            raw = resp.read(3_500_000)
            encoding = (resp.getheader("Content-Encoding") or "").lower()
            if encoding == "gzip" or raw.startswith(bytes.fromhex("1f8b")):
                raw = zlib.decompressobj(zlib.MAX_WBITS | 16).decompress(raw, 3_500_000)
            elif encoding == "deflate":
                raw = zlib.decompressobj().decompress(raw, 3_500_000)
            elif encoding not in ("", "identity"):
                raise ValueError("頁面編碼不受支援，可改用文字貼上")
            body = raw.decode("utf-8", errors="replace")
            break
        finally:
            conn.close()
            sock.close()
    else:
        raise ValueError("定價頁重新導向次數過多")

    if "text/plain" in ctype.lower():
        title = parsed.netloc
        clean_text = body.strip()[:24000]
    else:
        title, clean_text = clean_html_to_pricing_text(body)

    signals = pricing_signal_score(clean_text)
    return {
        "ok": True,
        "status": status,
        "requested_url": url,
        "final_url": final_url,
        "title": title,
        "clean_text": clean_text,
        "char_count": len(clean_text),
        "pricing_signals": signals,
        "content_hash": compute_content_hash(clean_text),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def find_wayback_snapshot(
    url: str,
    *,
    months_ago: int = 9,
    window_months: int = 5,
    timeout: int = 16,
) -> dict[str, str] | None:
    """Query Wayback Machine CDX API for a clean historical HTML capture."""
    now = datetime.now(timezone.utc)
    target_end = now - timedelta(days=max(90, (months_ago - window_months) * 30))
    target_start = now - timedelta(days=(months_ago + window_months) * 30)

    params = urlencode(
        {
            "url": url,
            "output": "json",
            "filter": ["statuscode:200", "mimetype:text/html"],
            "from": target_start.strftime("%Y%m%d"),
            "to": target_end.strftime("%Y%m%d"),
            "collapse": "timestamp:6",
            "limit": "8",
        },
        doseq=True,
    )
    cdx_url = f"https://web.archive.org/cdx/search/cdx?{params}"
    req = Request(cdx_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    ctx = ssl.create_default_context()
    try:
        with urlopen(req, timeout=timeout, context=ctx) as resp:
            rows = json.loads(resp.read(1_000_000).decode("utf-8", errors="replace"))
    except Exception:
        return None

    if not isinstance(rows, list) or len(rows) < 2:
        return None

    headers = rows[0]
    try:
        ts_idx = headers.index("timestamp")
        orig_idx = headers.index("original")
    except ValueError:
        return None

    # Prefer earliest snapshot in our target window so price changes are most visible
    row = rows[1]
    ts = str(row[ts_idx])
    orig = str(row[orig_idx])
    captured_date = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}"
    return {
        "timestamp": ts,
        "captured_at": f"{captured_date}T00:00:00+00:00",
        "captured_date": captured_date,
        "fetch_url": f"https://web.archive.org/web/{ts}id_/{quote(orig, safe=':/?&=')}",
        "public_url": f"https://web.archive.org/web/{ts}/{orig}",
    }


def fetch_wayback_pricing(url: str, *, months_ago: int = 9, timeout: int = 20) -> dict[str, Any] | None:
    """Locate and fetch a historical Wayback Machine snapshot for a pricing URL."""
    meta = find_wayback_snapshot(url, months_ago=months_ago, timeout=timeout)
    if not meta:
        return None
    try:
        fetched = fetch_url(meta["fetch_url"], timeout=timeout)
    except Exception:
        return None
    replay = urlparse(fetched["final_url"])
    if replay.hostname != "web.archive.org" or not replay.path.startswith(f"/web/{meta['timestamp']}"):
        return None
    if fetched["pricing_signals"] < 3 or fetched["char_count"] < 200:
        return None
    return {
        **fetched,
        "source_type": "wayback",
        "source_url": meta["public_url"],
        "captured_at": meta["captured_at"],
        "captured_date": meta["captured_date"],
    }
