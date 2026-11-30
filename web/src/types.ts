export type BillingModel =
  | "seat"
  | "usage"
  | "hybrid"
  | "flat"
  | "credits"
  | "freemium_tiered";

export type ChangeType =
  | "price_increase"
  | "price_decrease"
  | "free_tier_cut"
  | "billing_model_shift"
  | "tier_restructure"
  | "quota_change"
  | "no_change";

export type Severity = "high" | "medium" | "low";

export interface PricingPlan {
  name: string;
  tier_role: "free" | "starter" | "pro" | "team" | "enterprise" | "addon";
  monthly_price: number | null;
  annual_monthly_price: number | null;
  price_display: string;
  unit: string;
  free_quota: string;
  key_limits: string[];
  highlight_features: string[];
  evidence_quote: string;
}

export interface PricingSnapshot {
  usable?: boolean;
  id: string;
  captured_at: string;
  source_type: "live" | "wayback" | "manual_paste";
  source_url: string;
  content_hash: string;
  model_used: string;
  billing_model: BillingModel;
  currency: string;
  has_free_tier: boolean;
  annual_discount_note: string;
  extraction_confidence: "high" | "medium" | "low";
  page_summary: string;
  plans: PricingPlan[];
  raw_excerpt?: string;
}

export interface TierDiff {
  plan_name: string;
  action:
    | "increased"
    | "decreased"
    | "added"
    | "removed"
    | "quota_changed"
    | "model_changed"
    | "unchanged";
  old_price_display: string;
  new_price_display: string;
  pct_change: number | null;
  detail: string;
  evidence_old: string;
  evidence_new: string;
}

export interface ChangeEvent {
  id: string;
  vendor_slug: string;
  vendor_name: string;
  category: string;
  from_snapshot_id: string;
  to_snapshot_id: string;
  from_date: string;
  to_date: string;
  from_source_url: string;
  to_source_url: string;
  detected_at: string;
  model_used: string;
  has_material_change: boolean;
  change_type: ChangeType;
  severity: Severity;
  headline: string;
  summary: string;
  impact_for_buyers: string;
  tier_diffs: TierDiff[];
}

export interface VendorSummary {
  slug: string;
  name: string;
  category: string;
  pricing_url: string;
  homepage_url: string;
  tagline: string;
  is_custom: boolean;
  last_checked_at: string | null;
  snapshot_count: number;
  oldest_date: string | null;
  latest_date: string | null;
  billing_model: BillingModel | null;
  has_free_tier: boolean | null;
  annual_discount_note: string;
  currency?: string | null;
  entry_monthly_price: number | null;
  entry_price_display: string;
  team_monthly_price: number | null;
  plan_count: number;
  latest_plans: PricingPlan[];
  latest_source_url: string;
  latest_change: {
    id: string;
    has_material_change: boolean;
    change_type: ChangeType;
    severity: Severity;
    headline: string;
    from_date: string;
    to_date: string;
  } | null;
}

export interface VendorDetail {
  slug: string;
  name: string;
  category: string;
  pricing_url: string;
  homepage_url: string;
  tagline: string;
  is_custom: boolean;
  last_checked_at: string | null;
  snapshots: PricingSnapshot[];
}

export interface RadarStats {
  tracked_vendors: number;
  vendors_with_history: number;
  material_changes: number;
  high_alerts: number;
  model_shifts: number;
  price_increases: number;
  price_decreases: number;
  free_tier_cuts: number;
  total_snapshots: number;
}

export interface RadarPayload {
  updated_at: string;
  vertical_title: string;
  categories: string[];
  stats: RadarStats;
  vendors: VendorSummary[];
  changes: ChangeEvent[];
}

export interface HealthInfo {
  ok: boolean;
  has_server_key: boolean;
  default_model: string;
  session_total_usd: number;
  session_runs: number;
  tracked_vendors: number;
  total_changes: number;
}

export const CHANGE_TYPE_META: Record<
  ChangeType,
  { label: string; tone: "danger" | "success" | "shift" | "warn" | "neutral" }
> = {
  price_increase: { label: "調漲價格", tone: "danger" },
  free_tier_cut: { label: "收緊免費版", tone: "danger" },
  billing_model_shift: { label: "計費模式轉型", tone: "shift" },
  tier_restructure: { label: "方案重整", tone: "warn" },
  quota_change: { label: "配額條款異動", tone: "warn" },
  price_decrease: { label: "降價優惠", tone: "success" },
  no_change: { label: "模型未標記異動", tone: "neutral" },
};

export const BILLING_MODEL_LABELS: Record<BillingModel, string> = {
  seat: "席位訂閱制",
  usage: "用量計費",
  hybrid: "席位＋用量",
  flat: "固定月費",
  credits: "點數額度包",
  freemium_tiered: "分級訂閱制",
};

export const TIER_ACTION_META: Record<
  TierDiff["action"],
  { label: string; tone: "danger" | "success" | "shift" | "warn" | "neutral" }
> = {
  increased: { label: "漲價", tone: "danger" },
  removed: { label: "下架", tone: "danger" },
  decreased: { label: "降價", tone: "success" },
  added: { label: "新增檔位", tone: "success" },
  model_changed: { label: "計費轉型", tone: "shift" },
  quota_changed: { label: "配額調整", tone: "warn" },
  unchanged: { label: "未變動", tone: "neutral" },
};
