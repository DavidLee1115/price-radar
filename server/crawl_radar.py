#!/usr/bin/env python3
"""Live + Wayback Machine historical pricing crawler & AI diff builder for PriceRadar."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import _make_change_record, _make_snapshot_record
from extractor import (
    diff_pricing_snapshots,
    extract_pricing_snapshot,
    get_usage_summary,
    load_dotenv_chain,
)
from fetcher import fetch_url, fetch_wayback_pricing
from storage import (
    find_vendor,
    load_db,
    save_db,
    upsert_change_event,
    upsert_vendor_snapshot,
)
from watchlist_seed import SEED_VENDORS


def _fetch_vendor_pages(vendor: dict[str, Any], include_wayback: bool) -> dict[str, Any]:
    url = vendor["pricing_url"]
    live = None
    live_err = None
    try:
        res = fetch_url(url, timeout=16)
        if res["char_count"] >= 180 and res["pricing_signals"] >= 2:
            live = res
        else:
            live_err = f"low_signal(chars={res['char_count']},sig={res['pricing_signals']})"
    except Exception as exc:
        live_err = str(exc)[:90]

    wayback = None
    if include_wayback:
        for months in (10, 6, 14):
            wb = fetch_wayback_pricing(url, months_ago=months, timeout=18)
            if wb:
                wayback = wb
                break

    return {
        "vendor": vendor,
        "live": live,
        "live_err": live_err,
        "wayback": wayback,
    }


def run_crawl(
    *,
    model: str = "gpt-6.1-terra",
    include_wayback: bool = True,
    max_cost_usd: float = 2.50,
    limit: int | None = None,
    workers: int = 6,
) -> None:
    load_dotenv_chain()
    db = load_db()
    targets = SEED_VENDORS[:limit] if limit else list(SEED_VENDORS)

    print(f"[crawl] Fetching {len(targets)} pricing pages (wayback={include_wayback})...", flush=True)
    fetched_results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_fetch_vendor_pages, v, include_wayback): v for v in targets}
        for fut in as_completed(futs):
            res = fut.result()
            fetched_results.append(res)
            v = res["vendor"]
            l_stat = f"OK({res['live']['char_count']}c)" if res["live"] else f"SKIP({res['live_err']})"
            w_stat = f"WB({res['wayback']['captured_date']})" if res["wayback"] else "WB(none)"
            print(f"  - {v['name']:<16} live={l_stat:<26} {w_stat}", flush=True)

    # Restore seed order
    order_map = {v["slug"]: i for i, v in enumerate(targets)}
    fetched_results.sort(key=lambda r: order_map.get(r["vendor"]["slug"], 999))

    start_cost = get_usage_summary()["total_usd"]
    extracted_live = 0
    extracted_wb = 0
    diffs_material = 0

    for item in fetched_results:
        spent = get_usage_summary()["total_usd"] - start_cost
        if spent >= max_cost_usd:
            print(f"[crawl] Reached safety cost cap US${max_cost_usd:.2f} (spent US${spent:.4f}); stopping.", flush=True)
            break

        vendor_meta = item["vendor"]
        live = item["live"]
        wayback = item["wayback"]
        if not live and not wayback:
            continue

        existing_vendor = find_vendor(db, vendor_meta["slug"])
        existing_hashes = {s.get("content_hash") for s in (existing_vendor.get("snapshots", []) if existing_vendor else [])}

        wb_snap = None
        if wayback:
            if wayback["content_hash"] in existing_hashes and existing_vendor:
                wb_snap = next(
                    (s for s in existing_vendor["snapshots"] if s.get("content_hash") == wayback["content_hash"]),
                    None,
                )
            else:
                try:
                    ext, _ = extract_pricing_snapshot(
                        wayback["clean_text"],
                        vendor_name=vendor_meta["name"],
                        pricing_url=wayback["source_url"],
                        captured_at=wayback["captured_at"],
                        model=model,
                    )
                    wb_snap = _make_snapshot_record(
                        extracted=ext,
                        source_type="wayback",
                        source_url=wayback["source_url"],
                        captured_at=wayback["captured_at"],
                        content_hash=wayback["content_hash"],
                        raw_text=wayback["clean_text"],
                        model=model,
                    )
                    upsert_vendor_snapshot(db, vendor_meta=vendor_meta, snapshot=wb_snap)
                    existing_hashes.add(wayback["content_hash"])
                    extracted_wb += 1
                except Exception as exc:
                    print(f"  ! Wayback AI extract failed for {vendor_meta['name']}: {exc}", flush=True)

        live_snap = None
        if live:
            if live["content_hash"] in existing_hashes and existing_vendor:
                live_snap = next(
                    (s for s in existing_vendor["snapshots"] if s.get("content_hash") == live["content_hash"]),
                    None,
                )
            else:
                try:
                    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    ext, _ = extract_pricing_snapshot(
                        live["clean_text"],
                        vendor_name=vendor_meta["name"],
                        pricing_url=live["final_url"],
                        captured_at=now_iso,
                        model=model,
                    )
                    live_snap = _make_snapshot_record(
                        extracted=ext,
                        source_type="live",
                        source_url=live["final_url"],
                        captured_at=now_iso,
                        content_hash=live["content_hash"],
                        raw_text=live["clean_text"],
                        model=model,
                    )
                    upsert_vendor_snapshot(db, vendor_meta=vendor_meta, snapshot=live_snap)
                    extracted_live += 1
                except Exception as exc:
                    print(f"  ! Live AI extract failed for {vendor_meta['name']}: {exc}", flush=True)

        vendor = find_vendor(db, vendor_meta["slug"])
        if vendor and len(vendor.get("snapshots", [])) >= 2:
            snaps = vendor["snapshots"]
            old_s, new_s = snaps[-2], snaps[-1]
            change_id = f"{vendor['slug']}:{old_s['id']}->{new_s['id']}"
            already = any(c.get("id") == change_id for c in db.get("changes", []))
            if not already:
                try:
                    diff_res, _ = diff_pricing_snapshots(
                        vendor["name"],
                        old_s,
                        new_s,
                        model=model,
                    )
                    ev = _make_change_record(
                        vendor=vendor,
                        old_snap=old_s,
                        new_snap=new_s,
                        diff_result=diff_res,
                        model=model,
                    )
                    upsert_change_event(db, ev)
                    if ev.get("has_material_change"):
                        diffs_material += 1
                    print(
                        f"  * DIFF {vendor['name']:<15} material={ev['has_material_change']} "
                        f"type={ev['change_type']:<19} | {ev['headline']}",
                        flush=True,
                    )
                except Exception as exc:
                    print(f"  ! Diff failed for {vendor['name']}: {exc}", flush=True)

        save_db(db)

    total_spent = get_usage_summary()["total_usd"] - start_cost
    print(
        f"\n[crawl] Done! vendors={len(db.get('vendors', []))} live_extracted={extracted_live} "
        f"wayback_extracted={extracted_wb} material_diffs={diffs_material} run_cost=US${total_spent:.4f}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build real SaaS pricing & Wayback history DB")
    parser.add_argument("--model", default="gpt-6.1-terra")
    parser.add_argument("--no-wayback", action="store_true")
    parser.add_argument("--max-cost-usd", type=float, default=2.50)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    run_crawl(
        model=args.model,
        include_wayback=not args.no_wayback,
        max_cost_usd=args.max_cost_usd,
        limit=args.limit,
        workers=args.workers,
    )


if __name__ == "__main__":
    main()
