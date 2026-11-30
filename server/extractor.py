"""OpenAI Structured Outputs pricing extractor & historical diff analyst for PriceRadar."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

USAGE_LOG_PATH = ROOT / "server" / "data" / "usage_log.json"

MODEL_PRICING: dict[str, tuple[float, float]] = {
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-4o-mini": (0.15, 0.60),
}

SNAPSHOT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "vendor_name",
        "billing_model",
        "currency",
        "has_free_tier",
        "annual_discount_note",
        "extraction_confidence",
        "page_summary",
        "plans",
    ],
    "properties": {
        "vendor_name": {"type": "string"},
        "billing_model": {
            "type": "string",
            "enum": ["seat", "usage", "hybrid", "flat", "credits", "freemium_tiered"],
        },
        "currency": {"type": "string"},
        "has_free_tier": {"type": "boolean"},
        "annual_discount_note": {"type": "string"},
        "extraction_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "page_summary": {"type": "string"},
        "plans": {
            "type": "array",
            "minItems": 1,
            "maxItems": 10,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "name",
                    "tier_role",
                    "monthly_price",
                    "annual_monthly_price",
                    "price_display",
                    "unit",
                    "free_quota",
                    "key_limits",
                    "highlight_features",
                    "evidence_quote",
                ],
                "properties": {
                    "name": {"type": "string"},
                    "tier_role": {
                        "type": "string",
                        "enum": ["free", "starter", "pro", "team", "enterprise", "addon"],
                    },
                    "monthly_price": {"type": ["number", "null"]},
                    "annual_monthly_price": {"type": ["number", "null"]},
                    "price_display": {"type": "string"},
                    "unit": {"type": "string"},
                    "free_quota": {"type": "string"},
                    "key_limits": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
                    "highlight_features": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 6,
                    },
                    "evidence_quote": {"type": "string"},
                },
            },
        },
    },
}

DIFF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "has_material_change",
        "change_type",
        "severity",
        "headline",
        "summary",
        "impact_for_buyers",
        "tier_diffs",
    ],
    "properties": {
        "has_material_change": {"type": "boolean"},
        "change_type": {
            "type": "string",
            "enum": [
                "price_increase",
                "price_decrease",
                "free_tier_cut",
                "billing_model_shift",
                "tier_restructure",
                "quota_change",
                "no_change",
            ],
        },
        "severity": {"type": "string", "enum": ["high", "medium", "low"]},
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "impact_for_buyers": {"type": "string"},
        "tier_diffs": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "plan_name",
                    "action",
                    "old_price_display",
                    "new_price_display",
                    "pct_change",
                    "detail",
                    "evidence_old",
                    "evidence_new",
                ],
                "properties": {
                    "plan_name": {"type": "string"},
                    "action": {
                        "type": "string",
                        "enum": [
                            "increased",
                            "decreased",
                            "added",
                            "removed",
                            "quota_changed",
                            "model_changed",
                            "unchanged",
                        ],
                    },
                    "old_price_display": {"type": "string"},
                    "new_price_display": {"type": "string"},
                    "pct_change": {"type": ["number", "null"]},
                    "detail": {"type": "string"},
                    "evidence_old": {"type": "string"},
                    "evidence_new": {"type": "string"},
                },
            },
        },
    },
}

EXTRACT_SYSTEM_PROMPT = """你是專業的 SaaS 定價情報分析師。你的任務是從公開定價頁面的純文字內容中，精準抽取結構化方案表與原文證據。

嚴格規則：
1. **忠實於原文，絕不臆測或捏造價格**：
   - 若頁面上明確寫出月付價（例如 "$20/mo" 或 "$20 per user/month"），填 monthly_price: 20；若只寫年繳折算月價（例如 "$16/mo billed annually"），填 annual_monthly_price: 16，未標明的另一個填 null。
   - 若為客製報價（Custom / Contact Sales），monthly_price 與 annual_monthly_price 皆填 null，price_display 寫 "Custom"。
   - 若為免費方案，monthly_price 填 0，price_display 寫 "Free ($0)"。
2. **保留關鍵配額與限制**：
   - key_limits 務必抓出具體數字限制（如 "500 fast requests/mo"、"100 GB bandwidth"、"3 projects"、"50,000 MAU"、"credits" 規則等），這是日後偵測「變相漲價／縮水」的核心依據。
3. **evidence_quote 必須引用原文短句**：從輸入頁面摘錄 1–2 句能佐證該方案價格與配額的原始英文或原文片段（不超過 180 字元）。
4. **語言規範**：
   - page_summary、annual_discount_note、free_quota、key_limits、highlight_features 以精練、客觀的**繁體中文**撰寫（專有名詞、幣別、單位保留英文）。
   - plan name 與 price_display、evidence_quote 保留原文，方便人工核對。
5. **billing_model 分類**：
   - seat：主要按席位/人數月付或年付
   - usage：主要按用量（請求數、GB、郵件數、MAU）計費
   - credits：主要按點數/Token/訊息配額包計費
   - hybrid：席位固定月費＋超額用量或點數加購
   - flat：固定月費不限席位
   - freemium_tiered：個人/小團隊分級訂閱制"""

DIFF_SYSTEM_PROMPT = """你是嚴謹的 SaaS 改價情報主編（如同 Financial Times 科技定價專欄）。
請比對同一款 SaaS 產品的「舊版定價快照」與「新版定價快照」，判斷是否發生實質改價或條款變動，輸出可查證的編輯部改價簡報。

嚴格規則：
1. **絕不誇大或製造假異動**：如果兩份快照價格、方案結構、核心配額基本相同（只是抓取措辭或頁面排版微調），請務必將 has_material_change 設為 false、change_type 設為 "no_change"、severity 設為 "low"。
2. **精準分類 change_type**：
   - price_increase：主力付費方案調漲價格
   - price_decrease：主力付費方案降價
   - free_tier_cut：取消免費版或顯著縮減免費配額
   - billing_model_shift：計費邏輯改變（例如席位制改點數制、無限次改額度池、新增超額計費）
   - tier_restructure：新增高價位階（如 Max / Ultra / Pro+）、合併或下架舊方案
   - quota_change：名義價格未變，但配額、席位限制或包含功能顯著調整
3. **數字與漲跌幅嚴格計算**：pct_change 必須由舊價與新價精確計算（四捨五入至小數一位，例如 20 -> 25 為 25.0；20 -> 16 為 -20.0；無法量化則填 null）。
4. **編輯部文風**：
   - headline：18–34 字繁體中文標題，直指核心數字或機制變動（例：「新增 US$200 Ultra 檔位並將 Pro 改為動態用量池」）。
   - summary：2–3 句客觀事實摘要，不寫空洞形容詞。
   - impact_for_buyers：1–2 句給採購者／獨立開發者的具體續約或遷移建議。
5. **evidence_old / evidence_new**：引用兩份快照中的實際 evidence_quote 或價格欄位佐證。"""


def load_dotenv_chain() -> None:
    """Load configuration explicitly placed in this project."""
    for path in (ROOT / ".env",):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            val = v.strip().strip("\"'")
            if val:
                os.environ.setdefault(k.strip(), val)


def resolve_api_key(api_key: str | None = None) -> str:
    load_dotenv_chain()
    key = (api_key or os.environ.get("OPENAI_API_KEY") or "").strip()
    if not key:
        raise ValueError("尚未設定 OPENAI_API_KEY，請在 .env 填入或在右上角輸入自帶 Key（BYOK）。")
    return key


def calc_cost(model: str, in_tok: int, out_tok: int) -> float:
    in_rate, out_rate = MODEL_PRICING.get(model, (1.00, 5.00))
    return (in_tok / 1_000_000) * in_rate + (out_tok / 1_000_000) * out_rate


def record_usage(kind: str, model: str, in_tok: int, out_tok: int, cost_usd: float) -> dict[str, Any]:
    USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    log = (
        json.loads(USAGE_LOG_PATH.read_text(encoding="utf-8"))
        if USAGE_LOG_PATH.exists()
        else {"total_usd": 0.0, "runs": []}
    )
    entry = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,
        "model": model,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cost_usd": round(cost_usd, 6),
    }
    log["runs"].append(entry)
    log["total_usd"] = round(sum(r["cost_usd"] for r in log["runs"]), 6)
    USAGE_LOG_PATH.write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entry


def get_usage_summary() -> dict[str, Any]:
    if not USAGE_LOG_PATH.exists():
        return {"total_usd": 0.0, "runs": 0}
    log = json.loads(USAGE_LOG_PATH.read_text(encoding="utf-8"))
    return {"total_usd": log.get("total_usd", 0.0), "runs": len(log.get("runs", []))}


def _call_structured(
    *,
    model: str,
    instructions: str,
    user_payload: dict[str, Any],
    schema_name: str,
    schema: dict[str, Any],
    max_output_tokens: int = 4000,
    api_key: str | None = None,
    usage_kind: str = "extract",
) -> tuple[dict[str, Any], dict[str, Any]]:
    key = resolve_api_key(api_key)
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise ValueError("本機即時抽取需要先安裝 requirements.txt 中的套件") from exc
    client = OpenAI(api_key=key)
    req: dict[str, Any] = {
        "model": model,
        "instructions": instructions,
        "input": json.dumps(user_payload, ensure_ascii=False),
        "text": {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "strict": True,
                "schema": schema,
            }
        },
        "max_output_tokens": max_output_tokens,
        "store": False,
    }
    if model.startswith(("gpt-6", "gpt-5")):
        req["reasoning"] = {"effort": "none"}

    resp = client.responses.create(**req)
    parsed = json.loads(resp.output_text)
    in_tok = resp.usage.input_tokens if resp.usage else 0
    out_tok = resp.usage.output_tokens if resp.usage else 0
    cost_usd = calc_cost(model, in_tok, out_tok)
    usage = record_usage(usage_kind, model, in_tok, out_tok, cost_usd)
    return parsed, usage


def extract_pricing_snapshot(
    clean_text: str,
    *,
    vendor_name: str,
    pricing_url: str,
    captured_at: str,
    model: str = "gpt-6.1-terra",
    api_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Extract normalized pricing tiers and verbatim quotes from cleaned pricing text."""
    payload = {
        "vendor_name_hint": vendor_name,
        "pricing_url": pricing_url,
        "captured_at": captured_at,
        "pricing_page_text": clean_text[:20_000],
    }
    data, usage = _call_structured(
        model=model,
        instructions=EXTRACT_SYSTEM_PROMPT,
        user_payload=payload,
        schema_name="pricing_snapshot_extract",
        schema=SNAPSHOT_SCHEMA,
        max_output_tokens=3600,
        api_key=api_key,
        usage_kind="extract_snapshot",
    )
    return data, usage


def compute_deterministic_plan_delta(
    old_snap: dict[str, Any],
    new_snap: dict[str, Any],
) -> dict[str, Any]:
    """Quick deterministic plan price/name comparison to ground the AI diff."""
    old_plans = {p["name"].strip().lower(): p for p in old_snap.get("plans", [])}
    new_plans = {p["name"].strip().lower(): p for p in new_snap.get("plans", [])}

    added = [new_plans[k]["name"] for k in new_plans if k not in old_plans]
    removed = [old_plans[k]["name"] for k in old_plans if k not in new_plans]
    price_moves: list[dict[str, Any]] = []

    for k in old_plans:
        if k not in new_plans:
            continue
        op, np_ = old_plans[k], new_plans[k]
        if old_snap.get("currency") != new_snap.get("currency") or op.get("unit") != np_.get("unit"):
            continue
        o_price = op.get("monthly_price")
        n_price = np_.get("monthly_price")
        if o_price is None or n_price is None:
            o_price = op.get("annual_monthly_price")
            n_price = np_.get("annual_monthly_price")
        if isinstance(o_price, (int, float)) and isinstance(n_price, (int, float)) and o_price != n_price:
            pct = round(((n_price - o_price) / o_price) * 100, 1) if o_price > 0 else None
            price_moves.append(
                {
                    "plan": np_["name"],
                    "old": o_price,
                    "new": n_price,
                    "pct_change": pct,
                }
            )

    return {
        "billing_model_changed": old_snap.get("billing_model") != new_snap.get("billing_model"),
        "free_tier_changed": old_snap.get("has_free_tier") != new_snap.get("has_free_tier"),
        "added_plans": added,
        "removed_plans": removed,
        "numeric_price_moves": price_moves,
    }


def diff_pricing_snapshots(
    vendor_name: str,
    old_snap: dict[str, Any],
    new_snap: dict[str, Any],
    *,
    model: str = "gpt-6.1-terra",
    api_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compare two structured pricing snapshots and produce an editorial change brief."""
    hints = compute_deterministic_plan_delta(old_snap, new_snap)
    payload = {
        "vendor_name": vendor_name,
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
    data, usage = _call_structured(
        model=model,
        instructions=DIFF_SYSTEM_PROMPT,
        user_payload=payload,
        schema_name="pricing_snapshot_diff",
        schema=DIFF_SCHEMA,
        max_output_tokens=3600,
        api_key=api_key,
        usage_kind="diff_snapshots",
    )
    return data, usage
