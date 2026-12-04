#!/usr/bin/env python3
"""Multi-era Wayback + Live crawler and 50%-off OpenAI Batch API pipeline for PriceRadar Almanac.

Workflow:
  1. Crawl raw live + multi-era Wayback snapshots (2024 + 2025 + live 2026) with zero AI cost:
       python3 server/batch_pipeline.py crawl --workers 12
  2. Dry-run / submit / status / collect structured snapshot extraction via 50%-off Batch API:
       python3 server/batch_pipeline.py extract --dry-run
       python3 server/batch_pipeline.py extract --action submit
       python3 server/batch_pipeline.py extract --action status --batch-id <id>
       python3 server/batch_pipeline.py extract --action collect --batch-id <id>
  3. Dry-run / submit / status / collect consecutive snapshot diffs via 50%-off Batch API:
       python3 server/batch_pipeline.py diff --dry-run
       python3 server/batch_pipeline.py diff --action submit
       python3 server/batch_pipeline.py diff --action collect --batch-id <id>
  4. Export static bundle for zero-cost GitHub Pages deployment:
       python3 server/batch_pipeline.py export-static
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import _make_change_record, _make_snapshot_record
from extractor import (
    DIFF_SCHEMA,
    DIFF_SYSTEM_PROMPT,
    EXTRACT_SYSTEM_PROMPT,
    MODEL_PRICING,
    SNAPSHOT_SCHEMA,
    calc_cost,
    compute_deterministic_plan_delta,
    load_dotenv_chain,
    record_usage,
    resolve_api_key,
)
from evidence import reader_archive
from fetcher import fetch_url, fetch_wayback_pricing
from storage import (
    build_radar_payload,
    find_vendor,
    generate_weekly_brief_markdown,
    load_db,
    save_db,
    upsert_change_event,
    upsert_vendor_snapshot,
)
from watchlist_expanded import EXPANDED_CATEGORIES, EXPANDED_VENDORS

ROOT = Path(__file__).resolve().parents[1]
RAW_CACHE_DIR = ROOT / "server" / "data" / "raw_cache"
BATCH_DIR = ROOT / "server" / "data" / "batch"
STATIC_EXPORT_DIR = ROOT / "web" / "public" / "data"

# Era targets for multi-point historical timeline (months ago from today, with fallback offsets)
ERA_BUCKETS: list[tuple[str, tuple[int, ...]]] = [
    ("era_2024", (24, 21, 28)),
    ("era_2025", (12, 9, 15)),
]


def estimate_tokens(text: str) -> int:
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    ascii_chars = len(text) - non_ascii
    return int(non_ascii * 1.1 + ascii_chars * 0.3)


def _crawl_single_vendor(vendor: dict[str, Any], *, include_wayback: bool, force: bool) -> dict[str, Any]:
    RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_CACHE_DIR / f"{vendor['slug']}.json"
    if cache_path.exists() and not force:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        # Skip only if already crawled with multi-era schema AND has at least one capture
        if cached.get("schema_version") == 2 and len(cached.get("captures", [])) > 0:
            return {"vendor": vendor, "cached": True, "record": cached}

    url = vendor["pricing_url"]
    captures: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    errors: dict[str, str] = {}

    # 1. Historical Wayback eras (earliest first)
    if include_wayback:
        for era_name, offsets in ERA_BUCKETS:
            found = None
            for months in offsets:
                wb = fetch_wayback_pricing(url, months_ago=months, timeout=16)
                if wb:
                    found = wb
                    break
            if found:
                h = found["content_hash"]
                if h not in seen_hashes:
                    seen_hashes.add(h)
                    captures.append(
                        {
                            "era": era_name,
                            "source_type": "wayback",
                            "source_url": found["source_url"],
                            "captured_at": found["captured_at"],
                            "captured_date": found["captured_date"],
                            "content_hash": h,
                            "char_count": found["char_count"],
                            "pricing_signals": found["pricing_signals"],
                            "clean_text": found["clean_text"],
                        }
                    )
            else:
                errors[era_name] = "no_wayback_match"

    # 2. Live capture
    try:
        live = fetch_url(url, timeout=16)
        if live["char_count"] >= 180 and live["pricing_signals"] >= 2:
            h = live["content_hash"]
            if h not in seen_hashes:
                seen_hashes.add(h)
                now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
                captures.append(
                    {
                        "era": "live",
                        "source_type": "live",
                        "source_url": live["final_url"],
                        "captured_at": now_iso,
                        "captured_date": now_iso[:10],
                        "content_hash": h,
                        "char_count": live["char_count"],
                        "pricing_signals": live["pricing_signals"],
                        "clean_text": live["clean_text"],
                    }
                )
        else:
            errors["live"] = f"low_signal(chars={live['char_count']},sig={live['pricing_signals']})"
    except Exception as exc:
        errors["live"] = str(exc)[:100]

    captures.sort(key=lambda c: c.get("captured_at", ""))
    record = {
        "schema_version": 2,
        "crawled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "vendor": vendor,
        "captures": captures,
        "errors": errors,
    }
    cache_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"vendor": vendor, "cached": False, "record": record}


def cmd_crawl(args: argparse.Namespace) -> None:
    targets = EXPANDED_VENDORS[: args.limit] if args.limit else list(EXPANDED_VENDORS)
    print(
        f"[crawl] Crawling {len(targets)} SaaS vendors (wayback={not args.no_wayback}, workers={args.workers})...",
        flush=True,
    )
    ok_vendors = 0
    multi_era = 0
    total_caps = 0

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(_crawl_single_vendor, v, include_wayback=not args.no_wayback, force=args.force): v
            for v in targets
        }
        done = 0
        for fut in as_completed(futs):
            done += 1
            res = fut.result()
            rec = res["record"]
            caps = rec.get("captures", [])
            if caps:
                ok_vendors += 1
            if len(caps) >= 2:
                multi_era += 1
            total_caps += len(caps)
            eras = ",".join(f"{c['era']}:{c['captured_date']}" for c in caps) or "NONE"
            tag = "CACHE" if res["cached"] else "FETCH"
            print(f"  [{done:>3}/{len(targets)}] {tag} {res['vendor']['name']:<18} ({len(caps)}) {eras}", flush=True)

    print(
        f"\n[crawl] Summary: targets={len(targets)} reachable={ok_vendors} "
        f"with_history(2+ eras)={multi_era} unique_captures={total_caps}",
        flush=True,
    )


def _iter_pending_extractions(db: dict[str, Any], limit: int = 0) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Find all raw_cache captures whose content_hash is not already extracted in radar_db.json."""
    existing_by_slug: dict[str, set[str]] = {}
    for v in db.get("vendors", []):
        existing_by_slug[v["slug"]] = {s.get("content_hash", "") for s in v.get("snapshots", [])}

    pending: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if not RAW_CACHE_DIR.exists():
        return pending

    for vendor in EXPANDED_VENDORS:
        p = RAW_CACHE_DIR / f"{vendor['slug']}.json"
        if not p.exists():
            continue
        rec = json.loads(p.read_text(encoding="utf-8"))
        known = existing_by_slug.get(vendor["slug"], set())
        for cap in rec.get("captures", []):
            if cap["content_hash"] in known:
                continue
            pending.append((rec["vendor"], cap))
            if limit > 0 and len(pending) >= limit:
                return pending
    return pending


def _build_extract_body(vendor: dict[str, Any], cap: dict[str, Any], model: str, reasoning_effort: str) -> dict[str, Any]:
    payload = {
        "vendor_name_hint": vendor["name"],
        "pricing_url": cap["source_url"],
        "captured_at": cap["captured_at"],
        "pricing_page_text": cap["clean_text"][:20_000],
    }
    body: dict[str, Any] = {
        "model": model,
        "instructions": EXTRACT_SYSTEM_PROMPT,
        "input": json.dumps(payload, ensure_ascii=False),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "pricing_snapshot_extract",
                "strict": True,
                "schema": SNAPSHOT_SCHEMA,
            }
        },
        "max_output_tokens": 3600,
        "store": False,
    }
    if model.startswith(("gpt-6", "gpt-5")):
        body["reasoning"] = {"effort": reasoning_effort}
    return body


def _iter_pending_diffs(db: dict[str, Any], limit: int = 0) -> list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]]:
    """Find all consecutive snapshot pairs per vendor that do not have a diff event yet."""
    known_ids = {c.get("id") for c in db.get("changes", [])}
    pending: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    for v in db.get("vendors", []):
        snaps = sorted(v.get("snapshots", []), key=lambda s: s.get("captured_at", ""))
        for i in range(len(snaps) - 1):
            old_s, new_s = snaps[i], snaps[i + 1]
            cid = f"{v['slug']}:{old_s['id']}->{new_s['id']}"
            if cid in known_ids:
                continue
            pending.append((v, old_s, new_s))
            if limit > 0 and len(pending) >= limit:
                return pending
    return pending


def _build_diff_body(
    vendor: dict[str, Any],
    old_snap: dict[str, Any],
    new_snap: dict[str, Any],
    model: str,
    reasoning_effort: str,
) -> dict[str, Any]:
    hints = compute_deterministic_plan_delta(old_snap, new_snap)
    payload = {
        "vendor_name": vendor["name"],
        "deterministic_hints": hints,
        "old_snapshot": {
            "captured_at": old_snap.get("captured_at"),
            "source_type": old_snap.get("source_type"),
            "billing_model": old_snap.get("billing_model"),
            "has_free_tier": old_snap.get("has_free_tier"),
            "annual_discount_note": old_snap.get("annual_discount_note"),
            "plans": old_snap.get("plans", []),
        },
        "new_snapshot": {
            "captured_at": new_snap.get("captured_at"),
            "source_type": new_snap.get("source_type"),
            "billing_model": new_snap.get("billing_model"),
            "has_free_tier": new_snap.get("has_free_tier"),
            "annual_discount_note": new_snap.get("annual_discount_note"),
            "plans": new_snap.get("plans", []),
        },
    }
    body: dict[str, Any] = {
        "model": model,
        "instructions": DIFF_SYSTEM_PROMPT,
        "input": json.dumps(payload, ensure_ascii=False),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "pricing_snapshot_diff",
                "strict": True,
                "schema": DIFF_SCHEMA,
            }
        },
        "max_output_tokens": 3600,
        "store": False,
    }
    if model.startswith(("gpt-6", "gpt-5")):
        body["reasoning"] = {"effort": reasoning_effort}
    return body


def _extract_output_text(body: dict[str, Any]) -> str | None:
    if isinstance(body.get("output_text"), str) and body["output_text"]:
        return body["output_text"]
    for item in body.get("output", []):
        for part in item.get("content", []):
            if part.get("type") == "output_text" and part.get("text"):
                return part["text"]
    return None


def cmd_extract(args: argparse.Namespace) -> None:
    load_dotenv_chain()
    db = load_db()
    db["categories"] = EXPANDED_CATEGORIES
    db["vertical_title"] = "全球 SaaS 與 AI 開發工具定價年鑑（2024–2026）"

    if args.action == "status":
        from openai import OpenAI

        client = OpenAI(api_key=resolve_api_key())
        b = client.batches.retrieve(args.batch_id)
        print(json.dumps({"id": b.id, "status": b.status, "counts": b.request_counts.model_dump()}, indent=2))
        return

    if args.action == "collect":
        from openai import OpenAI

        BATCH_DIR.mkdir(parents=True, exist_ok=True)
        client = OpenAI(api_key=resolve_api_key())
        out_path = BATCH_DIR / f"{args.batch_id}.output.jsonl"
        meta_path = BATCH_DIR / f"{args.batch_id}.meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        if out_path.exists():
            content = out_path.read_text(encoding="utf-8")
        else:
            b = client.batches.retrieve(args.batch_id)
            if b.status != "completed" or not b.output_file_id:
                raise SystemExit(f"Batch {args.batch_id} not completed (status={b.status})")
            content = client.files.content(b.output_file_id).text
            out_path.write_text(content, encoding="utf-8")

        model_used = meta.get("model", args.model)
        lookup: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for vendor in EXPANDED_VENDORS:
            p = RAW_CACHE_DIR / f"{vendor['slug']}.json"
            if not p.exists():
                continue
            rec = json.loads(p.read_text(encoding="utf-8"))
            for cap in rec.get("captures", []):
                cid = f"{vendor['slug']}::{cap['content_hash']}"
                lookup[cid] = (rec["vendor"], cap)

        saved = 0
        failed = 0
        total_in = 0
        total_out = 0
        for line in content.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cid = row.get("custom_id", "")
            body = (row.get("response") or {}).get("body") or {}
            usage = body.get("usage") or {}
            total_in += usage.get("input_tokens", 0)
            total_out += usage.get("output_tokens", 0)
            txt = _extract_output_text(body)
            if not txt or cid not in lookup:
                failed += 1
                continue
            try:
                ext = json.loads(txt)
                vendor_meta, cap = lookup[cid]
                snap = _make_snapshot_record(
                    extracted=ext,
                    source_type=cap["source_type"],
                    source_url=cap["source_url"],
                    captured_at=cap["captured_at"],
                    content_hash=cap["content_hash"],
                    raw_text=cap["clean_text"],
                    model=model_used,
                )
                upsert_vendor_snapshot(db, vendor_meta=vendor_meta, snapshot=snap)
                saved += 1
            except Exception as exc:
                failed += 1
                print(f"  ! Failed parsing {cid}: {exc}", flush=True)

        save_db(db)
        batch_cost = calc_cost(model_used, total_in, total_out) * 0.5
        record_usage("batch_extract", model_used, total_in, total_out, batch_cost)
        print(
            f"[extract:collect] saved={saved} failed={failed} in={total_in:,} out={total_out:,} "
            f"batch_cost=US${batch_cost:.4f} total_vendors={len(db['vendors'])}",
            flush=True,
        )
        return

    pending = _iter_pending_extractions(db, limit=args.limit)
    if not pending:
        print("[extract] No pending snapshots to extract.", flush=True)
        return

    if args.dry_run:
        in_tok = sum(
            estimate_tokens(EXTRACT_SYSTEM_PROMPT) + estimate_tokens(cap["clean_text"][:20_000]) + 150
            for _, cap in pending
        )
        out_tok = len(pending) * 950
        sync_cost = calc_cost(args.model, in_tok, out_tok)
        print(f"=== PriceRadar Extract Dry Run ({args.model}, effort={args.reasoning}) ===")
        print(f"Pending snapshots   : {len(pending)}")
        print(f"Est. input tokens   : {in_tok:,}")
        print(f"Est. output tokens  : {out_tok:,}")
        print(f"Est. sync cost      : US${sync_cost:.4f}")
        print(f"Est. Batch API (50%): US${sync_cost * 0.5:.4f}")
        return

    from openai import OpenAI

    client = OpenAI(api_key=resolve_api_key())
    if args.mode == "sync":
        for idx, (vendor_meta, cap) in enumerate(pending, 1):
            body = _build_extract_body(vendor_meta, cap, args.model, args.reasoning)
            resp = client.responses.create(**body)
            ext = json.loads(resp.output_text)
            in_tok = resp.usage.input_tokens if resp.usage else 0
            out_tok = resp.usage.output_tokens if resp.usage else 0
            cost = calc_cost(args.model, in_tok, out_tok)
            record_usage("sync_extract", args.model, in_tok, out_tok, cost)
            snap = _make_snapshot_record(
                extracted=ext,
                source_type=cap["source_type"],
                source_url=cap["source_url"],
                captured_at=cap["captured_at"],
                content_hash=cap["content_hash"],
                raw_text=cap["clean_text"],
                model=args.model,
            )
            upsert_vendor_snapshot(db, vendor_meta=vendor_meta, snapshot=snap)
            save_db(db)
            print(
                f"  [{idx}/{len(pending)}] {vendor_meta['name']} ({cap['era']}) -> "
                f"{len(ext['plans'])} plans, US${cost:.4f}",
                flush=True,
            )
        return

    # Batch API submit
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    jsonl_path = BATCH_DIR / f"extract-{stamp}.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for vendor_meta, cap in pending:
            line = {
                "custom_id": f"{vendor_meta['slug']}::{cap['content_hash']}",
                "method": "POST",
                "url": "/v1/responses",
                "body": _build_extract_body(vendor_meta, cap, args.model, args.reasoning),
            }
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")

    uploaded = client.files.create(file=jsonl_path.open("rb"), purpose="batch")
    batch = client.batches.create(
        input_file_id=uploaded.id,
        endpoint="/v1/responses",
        completion_window="24h",
        metadata={"project": "price-radar", "stage": "extract", "model": args.model, "count": str(len(pending))},
    )
    meta = {
        "batch_id": batch.id,
        "stage": "extract",
        "model": args.model,
        "reasoning": args.reasoning,
        "count": len(pending),
        "input_file_id": uploaded.id,
        "jsonl": str(jsonl_path),
    }
    (BATCH_DIR / f"{batch.id}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[extract:submit] Submitted Batch API job: {batch.id} ({len(pending)} snapshots, model={args.model})")
    print(f"  Status : python3 server/batch_pipeline.py extract --action status --batch-id {batch.id}")
    print(f"  Collect: python3 server/batch_pipeline.py extract --action collect --batch-id {batch.id}")


def cmd_diff(args: argparse.Namespace) -> None:
    load_dotenv_chain()
    db = load_db()

    if args.action == "status":
        from openai import OpenAI

        client = OpenAI(api_key=resolve_api_key())
        b = client.batches.retrieve(args.batch_id)
        print(json.dumps({"id": b.id, "status": b.status, "counts": b.request_counts.model_dump()}, indent=2))
        return

    if args.action == "collect":
        from openai import OpenAI

        BATCH_DIR.mkdir(parents=True, exist_ok=True)
        client = OpenAI(api_key=resolve_api_key())
        out_path = BATCH_DIR / f"{args.batch_id}.output.jsonl"
        meta_path = BATCH_DIR / f"{args.batch_id}.meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        if out_path.exists():
            content = out_path.read_text(encoding="utf-8")
        else:
            b = client.batches.retrieve(args.batch_id)
            if b.status != "completed" or not b.output_file_id:
                raise SystemExit(f"Batch {args.batch_id} not completed (status={b.status})")
            content = client.files.content(b.output_file_id).text
            out_path.write_text(content, encoding="utf-8")

        model_used = meta.get("model", args.model)
        pair_map: dict[str, tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = {}
        for v in db.get("vendors", []):
            snaps = sorted(v.get("snapshots", []), key=lambda s: s.get("captured_at", ""))
            for i in range(len(snaps) - 1):
                cid = f"{v['slug']}:{snaps[i]['id']}->{snaps[i+1]['id']}"
                pair_map[cid] = (v, snaps[i], snaps[i + 1])

        saved = 0
        material = 0
        failed = 0
        total_in = 0
        total_out = 0
        for line in content.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cid = row.get("custom_id", "")
            body = (row.get("response") or {}).get("body") or {}
            usage = body.get("usage") or {}
            total_in += usage.get("input_tokens", 0)
            total_out += usage.get("output_tokens", 0)
            txt = _extract_output_text(body)
            if not txt or cid not in pair_map:
                failed += 1
                continue
            try:
                diff_res = json.loads(txt)
                v, old_s, new_s = pair_map[cid]
                ev = _make_change_record(
                    vendor=v,
                    old_snap=old_s,
                    new_snap=new_s,
                    diff_result=diff_res,
                    model=model_used,
                )
                upsert_change_event(db, ev)
                saved += 1
                if ev.get("has_material_change"):
                    material += 1
            except Exception as exc:
                failed += 1
                print(f"  ! Diff parse error {cid}: {exc}", flush=True)

        save_db(db)
        batch_cost = calc_cost(model_used, total_in, total_out) * 0.5
        record_usage("batch_diff", model_used, total_in, total_out, batch_cost)
        print(
            f"[diff:collect] saved={saved} material={material} failed={failed} "
            f"in={total_in:,} out={total_out:,} batch_cost=US${batch_cost:.4f}",
            flush=True,
        )
        return

    pending = _iter_pending_diffs(db, limit=args.limit)
    if not pending:
        print("[diff] No pending snapshot pairs to diff.", flush=True)
        return

    if args.dry_run:
        in_tok = sum(
            estimate_tokens(DIFF_SYSTEM_PROMPT)
            + estimate_tokens(json.dumps(old_s.get("plans", []), ensure_ascii=False))
            + estimate_tokens(json.dumps(new_s.get("plans", []), ensure_ascii=False))
            + 300
            for _, old_s, new_s in pending
        )
        out_tok = len(pending) * 750
        sync_cost = calc_cost(args.model, in_tok, out_tok)
        print(f"=== PriceRadar Diff Dry Run ({args.model}, effort={args.reasoning}) ===")
        print(f"Pending pairs       : {len(pending)}")
        print(f"Est. input tokens   : {in_tok:,}")
        print(f"Est. output tokens  : {out_tok:,}")
        print(f"Est. sync cost      : US${sync_cost:.4f}")
        print(f"Est. Batch API (50%): US${sync_cost * 0.5:.4f}")
        return

    from openai import OpenAI

    client = OpenAI(api_key=resolve_api_key())
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    jsonl_path = BATCH_DIR / f"diff-{stamp}.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for v, old_s, new_s in pending:
            cid = f"{v['slug']}:{old_s['id']}->{new_s['id']}"
            line = {
                "custom_id": cid,
                "method": "POST",
                "url": "/v1/responses",
                "body": _build_diff_body(v, old_s, new_s, args.model, args.reasoning),
            }
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")

    uploaded = client.files.create(file=jsonl_path.open("rb"), purpose="batch")
    batch = client.batches.create(
        input_file_id=uploaded.id,
        endpoint="/v1/responses",
        completion_window="24h",
        metadata={"project": "price-radar", "stage": "diff", "model": args.model, "count": str(len(pending))},
    )
    meta = {
        "batch_id": batch.id,
        "stage": "diff",
        "model": args.model,
        "reasoning": args.reasoning,
        "count": len(pending),
        "input_file_id": uploaded.id,
        "jsonl": str(jsonl_path),
    }
    (BATCH_DIR / f"{batch.id}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[diff:submit] Submitted Batch API job: {batch.id} ({len(pending)} pairs, model={args.model})")
    print(f"  Status : python3 server/batch_pipeline.py diff --action status --batch-id {batch.id}")
    print(f"  Collect: python3 server/batch_pipeline.py diff --action collect --batch-id {batch.id}")


def cmd_export_static(_args: argparse.Namespace) -> None:
    db = reader_archive(load_db())
    STATIC_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    radar_payload = build_radar_payload(db)
    brief_md = generate_weekly_brief_markdown(db, datetime.fromisoformat(db["updated_at"]))

    # Compact vendor details (omit huge raw_excerpt so static bundle loads fast)
    vendor_details: dict[str, Any] = {}
    for v in db.get("vendors", []):
        vendor_details[v["slug"]] = {
            "vendor": v,
            "changes": [c for c in db.get("changes", []) if c["vendor_slug"] == v["slug"]],
        }

    english_path = STATIC_EXPORT_DIR / "radar_en.json"
    if english_path.exists():
        pack = json.loads(english_path.read_text())
        pack.pop("report", None)
        pack["vendors"] = {k: v for k, v in pack["vendors"].items() if k in vendor_details}
        allowed = {c["id"] for c in db["changes"]}
        pack["changes"] = {k: v for k, v in pack["changes"].items() if k in allowed}
        english_path.write_text(json.dumps(pack, ensure_ascii=False, separators=(",", ":")))

    (STATIC_EXPORT_DIR / "radar.json").write_text(
        json.dumps(radar_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (STATIC_EXPORT_DIR / "vendors.json").write_text(
        json.dumps(vendor_details, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (STATIC_EXPORT_DIR / "brief.json").write_text(
        json.dumps(
            {
                "filename": f"price-radar-brief-{db['updated_at'][:10]}.md",
                "markdown": brief_md,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(
        f"[export-static] Exported {len(radar_payload['vendors'])} vendors & "
        f"{len(radar_payload['changes'])} diffs to {STATIC_EXPORT_DIR}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="PriceRadar Almanac multi-era crawler & Batch API pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_crawl = sub.add_parser("crawl", help="Fetch live + multi-era Wayback pricing snapshots (US$0)")
    p_crawl.add_argument("--workers", type=int, default=4)
    p_crawl.add_argument("--limit", type=int, default=0)
    p_crawl.add_argument("--no-wayback", action="store_true")
    p_crawl.add_argument("--force", action="store_true")

    for name in ("extract", "diff"):
        p = sub.add_parser(name, help=f"Run {name} via dry-run, sync, or 50%%-off Batch API")
        p.add_argument("--model", default="gpt-6.1-terra")
        p.add_argument("--reasoning", default="none", choices=["none", "low", "medium"])
        p.add_argument("--mode", default="batch", choices=["batch", "sync"])
        p.add_argument("--action", default="submit", choices=["submit", "status", "collect"])
        p.add_argument("--batch-id", default="")
        p.add_argument("--limit", type=int, default=0)
        p.add_argument("--dry-run", action="store_true")

    sub.add_parser("export-static", help="Export static JSON files for GitHub Pages")

    args = parser.parse_args()
    if args.cmd == "crawl":
        cmd_crawl(args)
    elif args.cmd == "extract":
        cmd_extract(args)
    elif args.cmd == "diff":
        cmd_diff(args)
    elif args.cmd == "export-static":
        cmd_export_static(args)


if __name__ == "__main__":
    main()
