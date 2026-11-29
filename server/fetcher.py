"""Resilient pricing page fetcher, HTML cleaner, content hasher, and Wayback Machine client."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import hashlib
from html.parser import HTMLParser
import json
import re
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
import zlib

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


def _decode_response(raw: bytes, encoding_header: str | None) -> str:
    enc = (encoding_header or "").lower()
    if "gzip" in enc:
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    elif "deflate" in enc:
        try:
            raw = zlib.decompress(raw)
        except Exception:
            try:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
            except Exception:
                pass
    return raw.decode("utf-8", errors="replace")


def fetch_url(url: str, timeout: int = 18) -> dict[str, Any]:
    """Fetch a public URL and extract clean pricing copy."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("請輸入有效的 http:// 或 https:// 定價頁網址")

    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Cache-Control": "no-cache",
        },
    )
    ctx = ssl.create_default_context()
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(req, timeout=timeout, context=ctx) as resp:
                status = getattr(resp, "status", 200)
                final_url = resp.geturl()
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read(3_500_000)
                body = _decode_response(raw, resp.headers.get("Content-Encoding"))
                last_exc = None
                break
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} 無法讀取頁面（可能設有反爬或防火牆，可改用「直接貼上定價頁文字」）") from exc
        except (URLError, TimeoutError, ssl.SSLError, OSError) as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.2 * (attempt + 1))
                continue
    if last_exc is not None:
        if isinstance(last_exc, TimeoutError):
            raise RuntimeError("連線逾時，請稍後再試或改用文字貼上模式") from last_exc
        reason = getattr(last_exc, "reason", str(last_exc))
        raise RuntimeError(f"連線失敗：{reason}") from last_exc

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
    if fetched["pricing_signals"] < 3 or fetched["char_count"] < 200:
        return None
    return {
        **fetched,
        "source_type": "wayback",
        "source_url": meta["public_url"],
        "captured_at": meta["captured_at"],
        "captured_date": meta["captured_date"],
    }
