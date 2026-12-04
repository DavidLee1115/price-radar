"""Reader archive provenance and isolated HTTP watchlist regression checks."""
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import evidence
import storage


class AuditTests(unittest.TestCase):
    def test_public_feed_rebuild_matches_and_excludes_redirects(self):
        with patch.object(evidence, "RAW", Path("/nonexistent-price-cache")):
            db = evidence.reader_archive(storage.load_db())
        public = json.loads((app.ROOT / "web/public/data/radar.json").read_text())
        self.assertEqual(storage.build_radar_payload(db), public)
        self.assertTrue(all(c["from_date"] < c["to_date"] for c in db["changes"]))
        for c in db["changes"]:
            if c["has_material_change"]:
                self.assertTrue(any(d["action"] != "unchanged" and d["evidence_old"] and d["evidence_new"]
                                    for d in c["tier_diffs"]))
        self.assertIsNotNone(storage.find_vendor(db, "fly-io"))  # docs.fly.io stays on fly.io
        for slug in ("cursor", "windsurf", "wandb", "tabnine"):
            self.assertIsNone(storage.find_vendor(db, slug))
            self.assertFalse(any(c["vendor_slug"] == slug for c in db["changes"]))

    def test_corrected_source_records_and_static_exports(self):
        db = storage.load_db()
        detail = json.loads((app.ROOT / "web/public/data/vendors.json").read_text())
        english = json.loads((app.ROOT / "web/public/data/radar_en.json").read_text())
        self.assertTrue(english["vendors"].keys() <= detail.keys())
        self.assertTrue(all(k.split(":")[0] in detail for k in english["changes"]))
        self.assertNotIn("windsurf", detail)
        self.assertNotIn("cursor", detail)
        cursor = storage.find_vendor(db, "cursor")["snapshots"]
        september = next(s for s in cursor if s["id"].startswith("2025-09-22"))
        self.assertEqual([(p["name"], p["monthly_price"]) for p in september["plans"]
                          if p["name"] in ("Pro", "Bugbot Pro")], [("Pro", 20), ("Bugbot Pro", 40)])
        team = next(p for p in cursor[-1]["plans"] if p["name"] == "Teams")
        self.assertIsNone(team["monthly_price"])
        self.assertEqual(team["price_display"], "$30+/user/month")
        event = next(c for c in db["changes"] if c["vendor_slug"] == "cursor" and c["from_date"] == "2025-09-22")
        team_change = next(d for d in event["tier_diffs"] if d["plan_name"].startswith("Teams"))
        self.assertIsNone(team_change["pct_change"])
        for v in db["vendors"]:
            for snap in v["snapshots"]:
                self.assertNotIn("raw_excerpt", snap)
        for data in [db, *(json.loads(path.read_text()) for path in (app.ROOT / "web/public/data").glob("*.json"))]:
            self.assertIsNone(evidence.EMAIL_LIKE.search(json.dumps(data, ensure_ascii=False)))
        circleci = storage.find_vendor(db, "circleci")
        captured = next(s for s in circleci["snapshots"] if s["id"] == "2025-07-24-wayback-16995348")
        self.assertTrue(all(len(v) < 1000 for p in captured["plans"] for v in p["key_limits"]))

    def test_real_http_watchlist_and_dedup_no_provider(self):
        source = storage.load_db()["vendors"][0]["snapshots"][0]
        extracted = {**source, "vendor_name": "Audit sample"}
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            seed = Path(tmp) / "seed.json"
            storage.save_db(storage._empty_db(), seed)
            stack.enter_context(patch.object(storage, "DB_PATH", seed))
            stack.enter_context(patch.object(app, "LOCAL_LEDGER", Path(tmp) / "workspace.json"))
            provider = stack.enter_context(patch.object(app, "extract_pricing_snapshot", return_value=(extracted, {"cost_usd": 0})))
            diff = stack.enter_context(patch.object(app, "diff_pricing_snapshots", return_value=(
                {"has_material_change": True, "change_type":"price_increase", "severity":"low",
                 "headline":"sample", "tier_diffs":[]}, {"cost_usd":0})))
            server = ThreadingHTTPServer(("127.0.0.1", 0), app.PriceRadarHandler)
            stack.callback(server.server_close)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(server.shutdown)
            def call(method, path, body=None):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                headers = {"Content-Type":"application/json","X-OpenAI-Key":"offline-fixture"}
                conn.request(method, path, json.dumps(body) if body is not None else None, headers)
                response = conn.getresponse()
                data = json.loads(response.read())
                conn.close()
                self.assertEqual(response.status, 200, data)
                return data
            payload = {"raw_text": "Pro plan $20 monthly", "vendor_name":"Audit sample", "save_to_watchlist":True}
            first = call("POST", "/api/inspect", payload)
            slug = first["saved_slug"]
            self.assertEqual(call("POST", "/api/inspect", payload)["saved_slug"], slug)
            self.assertTrue(call("POST", f"/api/vendor/{slug}/refresh", {"manual_text": payload["raw_text"]})["unchanged_hash"])
            self.assertEqual(provider.call_count, 1)
            self.assertEqual(provider.call_args.kwargs["api_key"], "offline-fixture")
            changed = call("POST", f"/api/vendor/{slug}/refresh", {"manual_text": "Pro plan $30 monthly"})
            self.assertTrue(changed["diff_event"]["has_material_change"])
            self.assertEqual(diff.call_count, 1)
            self.assertEqual(len(call("GET", f"/api/vendor/{slug}")["vendor"]["snapshots"]), 2)
            self.assertTrue(call("DELETE", f"/api/vendor/{slug}")["ok"])
            self.assertEqual(storage.load_db(seed)["vendors"], [])
