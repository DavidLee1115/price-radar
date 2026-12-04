#!/usr/bin/env python3
"""Zero-dependency HTTP API + static frontend server for 價變雷達 · PriceRadar."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from threading import Lock
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from extractor import (
    diff_pricing_snapshots,
    extract_pricing_snapshot,
    get_usage_summary,
    load_dotenv_chain,
)
from evidence import locate_quote, reader_archive
from fetcher import compute_content_hash, fetch_url, pricing_signal_score, public_target
from storage import (
    build_radar_payload,
    find_vendor,
    generate_weekly_brief_markdown,
    load_db as read_ledger,
    save_db as write_ledger,
    slugify,
    upsert_change_event,
    upsert_vendor_snapshot,
)

ROOT = Path(__file__).resolve().parents[1]
WEB_DIST = ROOT / "web" / "dist"
MUTATION_LOCK = Lock()
DEFAULT_MODEL = os.environ.get("PRICE_RADAR_MODEL", "gpt-6.1-terra")


LOCAL_LEDGER = ROOT / "server" / "data" / "workspace.json"


def load_db():
    return read_ledger(LOCAL_LEDGER if LOCAL_LEDGER.exists() else None)


def save_db(db):
    write_ledger(db, LOCAL_LEDGER)


def _make_snapshot_record(
    *,
    extracted: dict[str, Any],
    source_type: str,
    source_url: str,
    captured_at: str,
    content_hash: str,
    raw_text: str,
    model: str,
) -> dict[str, Any]:
    snap_date = captured_at[:10]
    text = " ".join(raw_text.split())
    plans = [{**p, "evidence_quote": locate_quote(p.get("evidence_quote"), text)} for p in extracted["plans"]]
    return {
        "id": f"{snap_date}-{source_type}-{content_hash[:8]}",
        "captured_at": captured_at,
        "source_type": source_type,
        "source_url": source_url,
        "content_hash": content_hash,
        "model_used": model,
        "billing_model": extracted["billing_model"],
        "currency": extracted["currency"],
        "has_free_tier": extracted["has_free_tier"],
        "annual_discount_note": extracted["annual_discount_note"],
        "extraction_confidence": extracted["extraction_confidence"],
        "page_summary": extracted["page_summary"],
        "plans": plans,
        "source_witnesses": list(dict.fromkeys(p["evidence_quote"] for p in plans if p["evidence_quote"])),
    }


def _make_change_record(
    *,
    vendor: dict[str, Any],
    old_snap: dict[str, Any],
    new_snap: dict[str, Any],
    diff_result: dict[str, Any],
    model: str,
) -> dict[str, Any]:
    from_date = old_snap["captured_at"][:10]
    to_date = new_snap["captured_at"][:10]
    return {
        "id": f"{vendor['slug']}:{old_snap['id']}->{new_snap['id']}",
        "vendor_slug": vendor["slug"],
        "vendor_name": vendor["name"],
        "category": vendor["category"],
        "from_snapshot_id": old_snap["id"],
        "to_snapshot_id": new_snap["id"],
        "from_date": from_date,
        "to_date": to_date,
        "from_source_url": old_snap.get("source_url") or vendor["pricing_url"],
        "to_source_url": new_snap.get("source_url") or vendor["pricing_url"],
        "detected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_used": model,
        **diff_result,
    }


class PriceRadarHandler(BaseHTTPRequestHandler):
    server_version = "PriceRadar/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[price-radar] {self.address_string()} - {fmt % args}", flush=True)

    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def parse_request(self):
        if not super().parse_request():
            return False
        if not self.allowed_host():
            self.send_error(403, "Local server address required")
            return False
        return True

    def allow_write(self):
        origin = self.headers.get("Origin")
        if (origin and origin != "http://" + self.headers["Host"]) or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self._send_json(403, {"error": "只允許本機同源操作"})
            return False
        if self.command == "POST" and self.headers.get_content_type() != "application/json":
            self._send_json(415, {"error": "需要 application/json"})
            return False
        return True

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status: int, text: str, content_type: str = "text/markdown; charset=utf-8") -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 8_000_000:
            raise ValueError("請求體積超過 8 MB 上限")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        body = json.loads(raw.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("JSON 必須是物件")
        return body

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.end_headers()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path

        if path == "/api/health":
            load_dotenv_chain()
            db = reader_archive(load_db())
            usage = get_usage_summary()
            self._send_json(
                200,
                {
                    "ok": True,
                    "has_server_key": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
                    "default_model": DEFAULT_MODEL,
                    "session_total_usd": usage["total_usd"],
                    "session_runs": usage["runs"],
                    "tracked_vendors": len(db.get("vendors", [])),
                    "total_changes": len(db.get("changes", [])),
                },
            )
            return

        if path == "/api/radar":
            db = reader_archive(load_db())
            self._send_json(200, build_radar_payload(db))
            return

        if path.startswith("/api/vendor/"):
            slug = unquote(path[len("/api/vendor/") :]).strip("/")
            db = reader_archive(load_db())
            vendor = find_vendor(db, slug)
            if not vendor:
                self._send_json(404, {"error": f"找不到監控標的：{slug}"})
                return
            vendor_changes = [c for c in db.get("changes", []) if c["vendor_slug"] == slug]
            self._send_json(200, {"vendor": vendor, "changes": vendor_changes})
            return

        if path == "/api/export/brief":
            db = reader_archive(load_db())
            md = generate_weekly_brief_markdown(db)
            self._send_json(
                200,
                {
                    "filename": f"price-radar-brief-{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.md",
                    "markdown": md,
                },
            )
            return

        # Serve static frontend from web/dist
        if WEB_DIST.exists():
            rel = path.lstrip("/") or "index.html"
            candidate = (WEB_DIST / rel).resolve()
            if not candidate.is_relative_to(WEB_DIST.resolve()) or not candidate.is_file():
                self._send_json(404, {"error": "Not found"})
                return
            data = candidate.read_bytes()
            ctype, _ = mimetypes.guess_type(str(candidate))
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self._send_json(404, {"error": "Not found"})

    def do_DELETE(self) -> None:
        if self.allow_write():
            with MUTATION_LOCK:
                self.handle_delete()

    def handle_delete(self) -> None:
        path = urlsplit(self.path).path
        if path.startswith("/api/vendor/"):
            slug = unquote(path[len("/api/vendor/") :]).strip("/")
            db = load_db()
            vendor = find_vendor(db, slug)
            if vendor and not vendor.get("is_custom"):
                self._send_json(403, {"error": "內建標的不支援移除"})
                return
            before = len(db.get("vendors", []))
            db["vendors"] = [v for v in db.get("vendors", []) if v["slug"] != slug]
            db["changes"] = [c for c in db.get("changes", []) if c["vendor_slug"] != slug]
            if len(db["vendors"]) == before:
                self._send_json(404, {"error": "找不到該監控標的"})
                return
            save_db(db)
            self._send_json(200, {"ok": True, "deleted": slug})
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.allow_write():
            with MUTATION_LOCK:
                self.handle_post()

    def handle_post(self) -> None:
        path = urlsplit(self.path).path
        byok = self.headers.get("X-OpenAI-Key")

        try:
            body = self._read_json()

            if path == "/api/inspect":
                url = str(body.get("url") or "").strip()
                raw_text = str(body.get("raw_text") or "").strip()
                vendor_name = str(body.get("vendor_name") or "").strip()
                category = str(body.get("category") or "自訂追蹤").strip()
                tagline = str(body.get("tagline") or "").strip()
                model = str(body.get("model") or DEFAULT_MODEL).strip()
                save_to_watchlist = bool(body.get("save_to_watchlist", False))

                if not url and not raw_text:
                    self._send_json(400, {"error": "請提供公開定價頁網址，或直接貼上定價頁文字內容"})
                    return

                now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
                if raw_text:
                    if url:
                        public_target(url)
                    clean_text = raw_text[:24000]
                    content_hash = compute_content_hash(clean_text)
                    source_type = "manual_paste"
                    source_url = url or "manual://pasted-pricing"
                    page_title = vendor_name or "自訂定價頁"
                else:
                    fetched = fetch_url(url)
                    clean_text = fetched["clean_text"]
                    if fetched["char_count"] < 120 or pricing_signal_score(clean_text) < 1:
                        self._send_json(
                            422,
                            {
                                "error": "該頁面可能需要前端 JS 渲染或防爬保護，無法抓到足夠定價文案。請切到「直接貼上定價頁文字」模式貼上即可秒拆！"
                            },
                        )
                        return
                    content_hash = fetched["content_hash"]
                    source_type = "live"
                    source_url = fetched["final_url"]
                    page_title = fetched["title"]

                if save_to_watchlist:
                    existing = next((v for v in load_db()["vendors"] if
                                    (vendor_name and v["slug"] == slugify(vendor_name)) or
                                    (url and v["pricing_url"] == url)), None)
                    if existing and existing["snapshots"] and existing["snapshots"][-1]["content_hash"] == content_hash:
                        self._send_json(200, {"ok": True, "vendor_name": existing["name"],
                                       "saved_slug": existing["slug"], "snapshot": existing["snapshots"][-1],
                                       "usage": {"total_cost_usd": 0}, "diff_event": None})
                        return

                name_hint = vendor_name or page_title.split("|")[0].split("-")[0].strip()[:40] or "Unnamed SaaS"
                extracted, extract_usage = extract_pricing_snapshot(
                    clean_text,
                    vendor_name=name_hint,
                    pricing_url=source_url,
                    captured_at=now_iso,
                    model=model,
                    api_key=byok,
                )

                snapshot = _make_snapshot_record(
                    extracted=extracted,
                    source_type=source_type,
                    source_url=source_url,
                    captured_at=now_iso,
                    content_hash=content_hash,
                    raw_text=clean_text,
                    model=model,
                )

                saved_slug = None
                diff_event = None
                diff_usage = None

                if save_to_watchlist:
                    db = load_db()
                    final_name = vendor_name or extracted.get("vendor_name") or name_hint
                    slug = existing["slug"] if existing else slugify(final_name)
                    collision = find_vendor(db, slug)
                    if collision and url and collision["pricing_url"] != url:
                        raise ValueError("該產品名稱已綁定其他網址，請提供不同名稱或在原產品檔案中巡檢")
                    vendor, prev_snap = upsert_vendor_snapshot(
                        db,
                        vendor_meta={
                            "slug": slug,
                            "name": final_name,
                            "category": category,
                            "pricing_url": url or source_url,
                            "homepage_url": url,
                            "tagline": tagline or extracted.get("page_summary", "")[:60],
                            "is_custom": True,
                        },
                        snapshot=snapshot,
                    )
                    if prev_snap and prev_snap.get("content_hash") != snapshot["content_hash"]:
                        diff_res, diff_usage = diff_pricing_snapshots(
                            vendor["name"],
                            prev_snap,
                            snapshot,
                            model=model,
                            api_key=byok,
                        )
                        diff_event = _make_change_record(
                            vendor=vendor,
                            old_snap=prev_snap,
                            new_snap=snapshot,
                            diff_result=diff_res,
                            model=model,
                        )
                        upsert_change_event(db, diff_event)
                    save_db(db)
                    saved_slug = slug

                self._send_json(
                    200,
                    {
                        "ok": True,
                        "vendor_name": vendor_name or extracted.get("vendor_name") or name_hint,
                        "snapshot": snapshot,
                        "saved_slug": saved_slug,
                        "diff_event": diff_event,
                        "usage": {
                            "extract": extract_usage,
                            "diff": diff_usage,
                            "total_cost_usd": round(
                                extract_usage["cost_usd"] + (diff_usage["cost_usd"] if diff_usage else 0.0),
                                6,
                            ),
                        },
                    },
                )
                return

            if path.startswith("/api/vendor/") and path.endswith("/refresh"):
                slug = unquote(path[len("/api/vendor/") : -len("/refresh")]).strip("/")
                model = str(body.get("model") or DEFAULT_MODEL).strip()
                manual_text = str(body.get("manual_text") or "").strip()
                force = bool(body.get("force", False))

                db = load_db()
                vendor = find_vendor(db, slug)
                if not vendor:
                    self._send_json(404, {"error": f"找不到監控標的：{slug}"})
                    return

                now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
                if manual_text:
                    clean_text = manual_text[:24000]
                    content_hash = compute_content_hash(clean_text)
                    source_type = "manual_paste"
                    source_url = vendor["pricing_url"]
                else:
                    fetched = fetch_url(vendor["pricing_url"])
                    clean_text = fetched["clean_text"]
                    if len(clean_text) < 120 or pricing_signal_score(clean_text) < 1:
                        raise ValueError("定價頁資訊不足，可改用文字貼上")
                    content_hash = fetched["content_hash"]
                    source_type = "live"
                    source_url = fetched["final_url"]

                latest_snap = vendor["snapshots"][-1] if vendor.get("snapshots") else None
                if not force and latest_snap and latest_snap.get("content_hash") == content_hash:
                    vendor["last_checked_at"] = now_iso
                    save_db(db)
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "unchanged_hash": True,
                            "cost_usd": 0.0,
                            "message": "定價頁正文指紋（SHA-256）與最新快照完全一致，已跳過 AI 抽取（本次花費 US$0）！",
                            "vendor": vendor,
                        },
                    )
                    return

                extracted, extract_usage = extract_pricing_snapshot(
                    clean_text,
                    vendor_name=vendor["name"],
                    pricing_url=source_url,
                    captured_at=now_iso,
                    model=model,
                    api_key=byok,
                )
                new_snap = _make_snapshot_record(
                    extracted=extracted,
                    source_type=source_type,
                    source_url=source_url,
                    captured_at=now_iso,
                    content_hash=content_hash,
                    raw_text=clean_text,
                    model=model,
                )
                vendor, prev_snap = upsert_vendor_snapshot(db, vendor_meta=vendor, snapshot=new_snap)

                diff_event = None
                diff_usage = None
                if prev_snap:
                    diff_res, diff_usage = diff_pricing_snapshots(
                        vendor["name"],
                        prev_snap,
                        new_snap,
                        model=model,
                        api_key=byok,
                    )
                    diff_event = _make_change_record(
                        vendor=vendor,
                        old_snap=prev_snap,
                        new_snap=new_snap,
                        diff_result=diff_res,
                        model=model,
                    )
                    upsert_change_event(db, diff_event)

                save_db(db)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "unchanged_hash": False,
                        "snapshot": new_snap,
                        "diff_event": diff_event,
                        "vendor": vendor,
                        "cost_usd": round(
                            extract_usage["cost_usd"] + (diff_usage["cost_usd"] if diff_usage else 0.0),
                            6,
                        ),
                    },
                )
                return

            self._send_json(404, {"error": "Unknown API endpoint"})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
        except RuntimeError as exc:
            self._send_json(502, {"error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"error": f"伺服器處理失敗：{exc}"})


def main() -> None:
    parser = argparse.ArgumentParser(description="PriceRadar HTTP server")
    parser.add_argument("--host", default="127.0.0.1", choices=("localhost", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()

    load_dotenv_chain()
    server = ThreadingHTTPServer((args.host, args.port), PriceRadarHandler)
    print(f"PriceRadar server listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down PriceRadar server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
