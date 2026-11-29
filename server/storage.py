"""JSON data store, snapshot ledger, and Weekly Pricing Radar Brief generator."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from watchlist_seed import CATEGORIES, SEED_VENDORS

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "server" / "data" / "radar_db.json"

CHANGE_TYPE_LABELS = {
    "price_increase": "調漲價格",
    "price_decrease": "降價優惠",
    "free_tier_cut": "收緊免費版",
    "billing_model_shift": "計費模式轉型",
    "tier_restructure": "方案重整",
    "quota_change": "配額與條款異動",
    "no_change": "維持原價",
}

BILLING_MODEL_LABELS = {
    "seat": "席位訂閱制",
    "usage": "用量計費",
    "hybrid": "席位＋用量混合",
    "flat": "固定月費",
    "credits": "點數／額度包",
    "freemium_tiered": "分級訂閱制",
}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return s or "custom-saas"


def _empty_db() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "vertical_title": "AI 開發與獨立開發者 SaaS 基礎設施",
        "categories": CATEGORIES,
        "vendors": [],
        "changes": [],
    }


def load_db() -> dict[str, Any]:
    if not DB_PATH.exists():
        return _empty_db()
    return json.loads(DB_PATH.read_text(encoding="utf-8"))


def save_db(db: dict[str, Any]) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tmp = DB_PATH.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(DB_PATH)


def find_vendor(db: dict[str, Any], slug: str) -> dict[str, Any] | None:
    for v in db.get("vendors", []):
        if v["slug"] == slug:
            return v
    return None


def compute_entry_and_team_prices(snapshot: dict[str, Any] | None) -> tuple[float | None, float | None, str]:
    """Extract representative paid entry monthly price and team monthly price."""
    if not snapshot:
        return None, None, "—"
    plans = snapshot.get("plans", [])
    paid_prices: list[float] = []
    team_price: float | None = None
    entry_display = "—"

    for p in plans:
        role = p.get("tier_role", "")
        price = p.get("monthly_price")
        if price is None:
            price = p.get("annual_monthly_price")
        if isinstance(price, (int, float)) and price > 0:
            paid_prices.append(float(price))
            if entry_display == "—" or float(price) == min(paid_prices):
                entry_display = p.get("price_display") or f"${price:g}"
            if role == "team" and team_price is None:
                team_price = float(price)

    entry = min(paid_prices) if paid_prices else None
    return entry, team_price, entry_display


def upsert_vendor_snapshot(
    db: dict[str, Any],
    *,
    vendor_meta: dict[str, Any],
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Add or update a vendor and append snapshot if content_hash is new. Returns (vendor, prev_snapshot)."""
    vendor = find_vendor(db, vendor_meta["slug"])
    if vendor is None:
        vendor = {
            "slug": vendor_meta["slug"],
            "name": vendor_meta["name"],
            "category": vendor_meta.get("category") or "自訂追蹤",
            "pricing_url": vendor_meta.get("pricing_url") or "",
            "homepage_url": vendor_meta.get("homepage_url") or "",
            "tagline": vendor_meta.get("tagline") or "",
            "is_custom": bool(vendor_meta.get("is_custom", False)),
            "last_checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "snapshots": [],
        }
        db.setdefault("vendors", []).append(vendor)
    else:
        vendor["last_checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if vendor_meta.get("pricing_url"):
            vendor["pricing_url"] = vendor_meta["pricing_url"]

    snaps = vendor.setdefault("snapshots", [])
    prev_snap = snaps[-1] if snaps else None

    # Deduplicate by exact captured_at + content_hash
    for idx, existing in enumerate(snaps):
        if existing.get("id") == snapshot.get("id"):
            snaps[idx] = snapshot
            return vendor, prev_snap

    snaps.append(snapshot)
    snaps.sort(key=lambda s: s.get("captured_at", ""))
    # Identify the snapshot right before the inserted one
    pos = next((i for i, s in enumerate(snaps) if s.get("id") == snapshot.get("id")), len(snaps) - 1)
    prev_before = snaps[pos - 1] if pos > 0 else None
    return vendor, prev_before


def upsert_change_event(db: dict[str, Any], event: dict[str, Any]) -> None:
    changes = db.setdefault("changes", [])
    for idx, existing in enumerate(changes):
        if existing.get("id") == event.get("id"):
            changes[idx] = event
            return
    changes.append(event)
    sev_order = {"high": 0, "medium": 1, "low": 2}
    changes.sort(
        key=lambda c: (
            0 if c.get("has_material_change") else 1,
            sev_order.get(c.get("severity", "low"), 3),
            c.get("to_date", ""),
        )
    )


def build_radar_payload(db: dict[str, Any]) -> dict[str, Any]:
    """Assemble lightweight summary payload for the frontend Radar Feed and Matrix."""
    changes = db.get("changes", [])
    change_by_vendor: dict[str, dict[str, Any]] = {}
    for ch in changes:
        slug = ch["vendor_slug"]
        if slug not in change_by_vendor:
            change_by_vendor[slug] = ch

    vendor_rows: list[dict[str, Any]] = []
    material_changes = [c for c in changes if c.get("has_material_change")]

    for v in db.get("vendors", []):
        snaps = v.get("snapshots", [])
        latest = snaps[-1] if snaps else None
        oldest = snaps[0] if len(snaps) >= 2 else None
        entry_price, team_price, entry_display = compute_entry_and_team_prices(latest)
        latest_ch = change_by_vendor.get(v["slug"])

        vendor_rows.append(
            {
                "slug": v["slug"],
                "name": v["name"],
                "category": v["category"],
                "pricing_url": v["pricing_url"],
                "homepage_url": v.get("homepage_url", ""),
                "tagline": v.get("tagline", ""),
                "is_custom": v.get("is_custom", False),
                "last_checked_at": v.get("last_checked_at"),
                "snapshot_count": len(snaps),
                "oldest_date": (oldest.get("captured_at") or "")[:10] if oldest else None,
                "latest_date": (latest.get("captured_at") or "")[:10] if latest else None,
                "billing_model": latest.get("billing_model") if latest else None,
                "has_free_tier": latest.get("has_free_tier") if latest else None,
                "annual_discount_note": latest.get("annual_discount_note") if latest else "",
                "entry_monthly_price": entry_price,
                "entry_price_display": entry_display,
                "team_monthly_price": team_price,
                "plan_count": len(latest.get("plans", [])) if latest else 0,
                "latest_plans": latest.get("plans", []) if latest else [],
                "latest_source_url": latest.get("source_url") if latest else v["pricing_url"],
                "latest_change": (
                    {
                        "id": latest_ch["id"],
                        "has_material_change": latest_ch["has_material_change"],
                        "change_type": latest_ch["change_type"],
                        "severity": latest_ch["severity"],
                        "headline": latest_ch["headline"],
                        "from_date": latest_ch["from_date"],
                        "to_date": latest_ch["to_date"],
                    }
                    if latest_ch
                    else None
                ),
            }
        )

    counts_by_type: dict[str, int] = {}
    for c in material_changes:
        ct = c.get("change_type", "quota_change")
        counts_by_type[ct] = counts_by_type.get(ct, 0) + 1

    alert_count = sum(
        1
        for c in material_changes
        if c.get("change_type") in ("price_increase", "free_tier_cut") or c.get("severity") == "high"
    )

    stats = {
        "tracked_vendors": len(vendor_rows),
        "vendors_with_history": sum(1 for v in vendor_rows if v["snapshot_count"] >= 2),
        "material_changes": len(material_changes),
        "high_alerts": alert_count,
        "model_shifts": counts_by_type.get("billing_model_shift", 0),
        "price_increases": counts_by_type.get("price_increase", 0),
        "price_decreases": counts_by_type.get("price_decrease", 0),
        "free_tier_cuts": counts_by_type.get("free_tier_cut", 0),
        "total_snapshots": sum(v["snapshot_count"] for v in vendor_rows),
    }

    return {
        "updated_at": db.get("updated_at"),
        "vertical_title": db.get("vertical_title", "AI 開發與獨立開發者 SaaS 基礎設施"),
        "categories": db.get("categories", CATEGORIES),
        "stats": stats,
        "vendors": vendor_rows,
        "changes": changes,
    }


def generate_weekly_brief_markdown(db: dict[str, Any]) -> str:
    """Render an editorial Markdown weekly pricing radar report ready for sharing."""
    payload = build_radar_payload(db)
    stats = payload["stats"]
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    lines = [
        f"# 價變雷達週報 · {payload['vertical_title']}",
        f"> 更新日期：{today} ｜ 監控標的：{stats['tracked_vendors']} 家 ｜ 歷史雙期對照：{stats['vendors_with_history']} 家 ｜ 偵測實質異動：{stats['material_changes']} 起",
        "",
        "## 一、重點改價與條款警報",
        "",
    ]

    material = [c for c in payload["changes"] if c.get("has_material_change")]
    if not material:
        lines.append("本期監控標的均維持原公開定價，未偵測到實質方案變動。")
    else:
        for idx, ch in enumerate(material, 1):
            label = CHANGE_TYPE_LABELS.get(ch["change_type"], ch["change_type"])
            sev = {"high": "高關注", "medium": "中關注", "low": "觀察"}.get(ch["severity"], "觀察")
            lines.append(f"### {idx}. {ch['vendor_name']} — {ch['headline']}")
            lines.append(
                f"- **類型**：`{label}`（{sev}）｜**對照區間**：`{ch['from_date']}` → `{ch['to_date']}`"
            )
            lines.append(f"- **事實摘要**：{ch['summary']}")
            lines.append(f"- **採購／續約建議**：{ch['impact_for_buyers']}")
            for td in ch.get("tier_diffs", []):
                if td.get("action") == "unchanged":
                    continue
                pct = f" ({td['pct_change']:+.1f}%)" if isinstance(td.get("pct_change"), (int, float)) else ""
                lines.append(
                    f"  - `{td['plan_name']}`：{td['old_price_display']} → {td['new_price_display']}{pct} — {td['detail']}"
                )
            lines.append(
                f"- **查證來源**：[歷史快照]({ch['from_source_url']}) ｜ [最新定價頁]({ch['to_source_url']})"
            )
            lines.append("")

    lines.extend(
        [
            "## 二、追蹤標的最新定價速查表",
            "",
            "| 產品 | 分類 | 計費模式 | 免費版 | 入門付費價 | 方案數 | 最近狀態 |",
            "| :--- | :--- | :--- | :---: | :--- | :---: | :--- |",
        ]
    )
    for v in payload["vendors"]:
        bm = BILLING_MODEL_LABELS.get(v.get("billing_model") or "", "—")
        free = "有" if v.get("has_free_tier") else ("無" if v.get("has_free_tier") is False else "—")
        ch_lbl = (
            CHANGE_TYPE_LABELS.get(v["latest_change"]["change_type"], "有異動")
            if v.get("latest_change") and v["latest_change"].get("has_material_change")
            else "穩定／單期"
        )
        lines.append(
            f"| [{v['name']}]({v['pricing_url']}) | {v['category']} | {bm} | {free} | "
            f"{v['entry_price_display']} | {v['plan_count']} | {ch_lbl} |"
        )

    lines.append("")
    lines.append("---\n*Generated by 價變雷達 · PriceRadar（所有數據附公開來源與原文引用，請以官方最終結帳頁為準）*")
    return "\n".join(lines)


def ensure_seed_watchlist() -> list[dict[str, Any]]:
    return list(SEED_VENDORS)
