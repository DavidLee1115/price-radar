"""Unit tests for PriceRadar HTML cleaner, deterministic delta, storage, and brief export."""

from __future__ import annotations

from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from extractor import calc_cost, compute_deterministic_plan_delta
from fetcher import clean_html_to_pricing_text, compute_content_hash, pricing_signal_score
from storage import (
    _empty_db,
    build_radar_payload,
    compute_entry_and_team_prices,
    generate_weekly_brief_markdown,
    slugify,
    upsert_change_event,
    upsert_vendor_snapshot,
)


class PriceRadarCoreTests(unittest.TestCase):
    def test_html_cleaner_strips_scripts_and_preserves_prices(self) -> None:
        html = """
        <html>
          <head><title>Acme Cloud Pricing</title><style>body{color:red;}</style></head>
          <body>
            <script>window.__secret = 123;</script>
            <h1>Simple, transparent pricing</h1>
            <div><h2>Free</h2><p>$0 / month</p><ul><li>100 requests/day</li></ul></div>
            <div><h2>Pro</h2><p>$20 / user / month</p><ul><li>500 fast requests</li></ul></div>
          </body>
        </html>
        """
        title, text = clean_html_to_pricing_text(html)
        self.assertEqual(title, "Acme Cloud Pricing")
        self.assertNotIn("__secret", text)
        self.assertIn("$20 / user / month", text)
        self.assertGreaterEqual(pricing_signal_score(text), 4)

    def test_content_hash_ignores_whitespace_churn(self) -> None:
        a = "Pro Plan  $20 / month\n\n500 fast requests"
        b = "  pro plan $20 / month   500 fast requests  "
        self.assertEqual(compute_content_hash(a), compute_content_hash(b))

    def test_deterministic_delta_detects_price_increase_and_new_tier(self) -> None:
        old_snap = {
            "billing_model": "seat",
            "has_free_tier": True,
            "plans": [
                {"name": "Free", "monthly_price": 0, "annual_monthly_price": 0},
                {"name": "Pro", "monthly_price": 20, "annual_monthly_price": 16},
            ],
        }
        new_snap = {
            "billing_model": "hybrid",
            "has_free_tier": True,
            "plans": [
                {"name": "Free", "monthly_price": 0, "annual_monthly_price": 0},
                {"name": "Pro", "monthly_price": 25, "annual_monthly_price": 20},
                {"name": "Ultra", "monthly_price": 200, "annual_monthly_price": None},
            ],
        }
        delta = compute_deterministic_plan_delta(old_snap, new_snap)
        self.assertTrue(delta["billing_model_changed"])
        self.assertEqual(delta["added_plans"], ["Ultra"])
        self.assertEqual(len(delta["numeric_price_moves"]), 1)
        self.assertEqual(delta["numeric_price_moves"][0]["pct_change"], 25.0)

    def test_storage_upsert_payload_and_weekly_brief(self) -> None:
        db = _empty_db()
        vmeta = {
            "slug": slugify("Acme AI"),
            "name": "Acme AI",
            "category": "AI 編程與代理",
            "pricing_url": "https://acme.example/pricing",
            "tagline": "Test SaaS",
        }
        s1 = {
            "id": "2025-11-01-wayback-aaaa1111",
            "captured_at": "2025-11-01T00:00:00+00:00",
            "source_type": "wayback",
            "source_url": "https://web.archive.org/web/20251101/https://acme.example/pricing",
            "content_hash": "aaaa1111",
            "billing_model": "seat",
            "currency": "USD",
            "has_free_tier": True,
            "annual_discount_note": "年繳省 20%",
            "plans": [
                {
                    "name": "Pro",
                    "tier_role": "pro",
                    "monthly_price": 20,
                    "annual_monthly_price": 16,
                    "price_display": "$20/mo",
                    "unit": "per seat/mo",
                    "free_quota": "無",
                    "key_limits": ["500 req/mo"],
                    "highlight_features": ["Fast completions"],
                    "evidence_quote": "Pro $20/mo includes 500 fast requests.",
                }
            ],
        }
        s2 = {
            **s1,
            "id": "2026-11-28-live-bbbb2222",
            "captured_at": "2026-11-28T00:00:00+00:00",
            "source_type": "live",
            "source_url": "https://acme.example/pricing",
            "content_hash": "bbbb2222",
            "plans": [
                {
                    **s1["plans"][0],
                    "monthly_price": 25,
                    "price_display": "$25/mo",
                    "evidence_quote": "Pro $25/mo includes 500 fast requests.",
                }
            ],
        }
        _, prev1 = upsert_vendor_snapshot(db, vendor_meta=vmeta, snapshot=s1)
        self.assertIsNone(prev1)
        _, prev2 = upsert_vendor_snapshot(db, vendor_meta=vmeta, snapshot=s2)
        self.assertEqual(prev2["id"], s1["id"])

        upsert_change_event(
            db,
            {
                "id": "acme-ai:s1->s2",
                "vendor_slug": "acme-ai",
                "vendor_name": "Acme AI",
                "category": "AI 編程與代理",
                "detected_at": "2026-11-29T00:00:00+00:00",
                "from_snapshot_id":s1["id"], "to_snapshot_id":s2["id"],
                "from_date": "2025-11-01",
                "to_date": "2026-11-28",
                "from_source_url": s1["source_url"],
                "to_source_url": s2["source_url"],
                "has_material_change": True,
                "change_type": "price_increase",
                "severity": "high",
                "headline": "Pro 方案月費由 US$20 調漲至 US$25（+25%）",
                "summary": "主力 Pro 席位單價調漲 25%，核心配額未同步擴充。",
                "impact_for_buyers": "建議於續約前鎖定年繳方案以抵銷漲幅。",
                "tier_diffs": [
                    {
                        "plan_name": "Pro",
                        "action": "increased",
                        "old_price_display": "$20/mo",
                        "new_price_display": "$25/mo",
                        "pct_change": 25.0,
                        "detail": "月費調漲 $5",
                        "evidence_old": "Pro $20/mo",
                        "evidence_new": "Pro $25/mo",
                    }
                ],
            },
        )
        payload = build_radar_payload(db)
        self.assertEqual(payload["stats"]["tracked_vendors"], 1)
        self.assertEqual(payload["stats"]["material_changes"], 1)
        entry, _, display = compute_entry_and_team_prices(s2)
        self.assertEqual(entry, 25.0)
        self.assertEqual(display, "$25/mo")

        md = generate_weekly_brief_markdown(db, datetime(2026, 11, 30, tzinfo=timezone.utc))
        self.assertIn("Acme AI", md)
        self.assertIn("+25.0%", md)
        self.assertNotIn("+25.0%", generate_weekly_brief_markdown(db, datetime(2026, 12, 8, tzinfo=timezone.utc)))

    def test_cost_calculation(self) -> None:
        self.assertAlmostEqual(calc_cost("gpt-6.1-terra", 1_000_000, 0), 1.0)
        self.assertAlmostEqual(calc_cost("gpt-6-luna", 1_000_000, 1_000_000), 0.6)

    def test_live_http_endpoints_and_static_bundle(self) -> None:
        import io
        import json

        from app import PriceRadarHandler

        def invoke_get(route: str) -> tuple[int, bytes]:
            handler = PriceRadarHandler.__new__(PriceRadarHandler)
            handler.path = route
            handler.headers = {}
            handler.request_version = "HTTP/1.1"
            handler.command = "GET"
            handler.client_address = ("127.0.0.1", 0)
            out = io.BytesIO()
            status_box: list[int] = []

            def send_response(code: int, message: str | None = None) -> None:
                status_box.append(code)

            handler.send_response = send_response  # type: ignore[method-assign]
            handler.send_header = lambda k, v: None  # type: ignore[method-assign]
            handler.end_headers = lambda: None  # type: ignore[method-assign]
            handler.wfile = out  # type: ignore[assignment]
            handler.do_GET()
            return status_box[0], out.getvalue()

        st, body = invoke_get("/api/health")
        self.assertEqual(st, 200)
        health = json.loads(body.decode("utf-8"))
        self.assertTrue(health["ok"])
        self.assertGreaterEqual(health["tracked_vendors"], 25)

        st, body = invoke_get("/api/radar")
        self.assertEqual(st, 200)
        radar = json.loads(body.decode("utf-8"))
        self.assertGreaterEqual(radar["stats"]["material_changes"], 10)
        self.assertGreaterEqual(len(radar["vendors"]), 25)

        st, body = invoke_get("/api/vendor/linear")
        self.assertEqual(st, 200)
        detail = json.loads(body.decode("utf-8"))
        self.assertEqual(detail["vendor"]["slug"], "linear")
        self.assertGreaterEqual(len(detail["vendor"]["snapshots"]), 2)

        st, body = invoke_get("/api/export/brief")
        self.assertEqual(st, 200)
        brief = json.loads(body.decode("utf-8"))
        self.assertIn("價變雷達週報", brief["markdown"])

        st, body = invoke_get("/")
        self.assertEqual(st, 200)
        self.assertIn("價變雷達", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
