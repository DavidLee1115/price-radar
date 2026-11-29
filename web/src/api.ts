import type { ChangeEvent, HealthInfo, PricingSnapshot, RadarPayload, VendorDetail } from "./types";

const BYOK_KEY = "price-radar-openai-key";

export function getStoredByok(): string {
  try {
    return window.localStorage.getItem(BYOK_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredByok(key: string): void {
  try {
    if (key.trim()) {
      window.localStorage.setItem(BYOK_KEY, key.trim());
    } else {
      window.localStorage.removeItem(BYOK_KEY);
    }
  } catch {
    // ignore
  }
}

function buildHeaders(extra?: Record<string, string>): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(extra || {}),
  };
  const byok = getStoredByok();
  if (byok) {
    headers["X-OpenAI-Key"] = byok;
  }
  return headers;
}

async function handleJson<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((data as { error?: string }).error || `HTTP ${res.status}`);
  }
  return data as T;
}

let staticModeDetected = false;
let staticVendorsCache: Record<string, { vendor: VendorDetail; changes: ChangeEvent[] }> | null = null;

function staticAssetUrl(relPath: string): string {
  const base = (import.meta.env.BASE_URL || "./").replace(/\/+$/, "");
  return `${base}/${relPath.replace(/^\/+/, "")}`;
}

async function fetchStaticJson<T>(relPath: string): Promise<T> {
  const res = await fetch(staticAssetUrl(relPath));
  if (!res.ok) {
    throw new Error(`無法載入靜態資料 ${relPath} (HTTP ${res.status})`);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthInfo> {
  try {
    const res = await fetch("/api/health");
    const ctype = res.headers.get("content-type") || "";
    if (res.ok && ctype.includes("application/json")) {
      return (await res.json()) as HealthInfo;
    }
  } catch {
    // Fall through to static mode
  }
  staticModeDetected = true;
  const radar = await fetchStaticJson<RadarPayload>("data/radar.json");
  return {
    ok: true,
    has_server_key: false,
    default_model: "gpt-6.1-terra",
    session_total_usd: 0,
    session_runs: 0,
    tracked_vendors: radar.stats.tracked_vendors,
    total_changes: radar.changes.length,
  };
}

export async function fetchRadar(): Promise<RadarPayload> {
  if (!staticModeDetected) {
    try {
      const res = await fetch("/api/radar");
      const ctype = res.headers.get("content-type") || "";
      if (res.ok && ctype.includes("application/json")) {
        return (await res.json()) as RadarPayload;
      }
    } catch {
      // Fall through to static mode
    }
    staticModeDetected = true;
  }
  return fetchStaticJson<RadarPayload>("data/radar.json");
}

export async function fetchVendorDetail(
  slug: string
): Promise<{ vendor: VendorDetail; changes: ChangeEvent[] }> {
  if (!staticModeDetected) {
    try {
      const res = await fetch(`/api/vendor/${encodeURIComponent(slug)}`);
      const ctype = res.headers.get("content-type") || "";
      if (res.ok && ctype.includes("application/json")) {
        return (await res.json()) as { vendor: VendorDetail; changes: ChangeEvent[] };
      }
    } catch {
      // Fall through to static mode
    }
    staticModeDetected = true;
  }
  if (!staticVendorsCache) {
    staticVendorsCache = await fetchStaticJson<Record<string, { vendor: VendorDetail; changes: ChangeEvent[] }>>(
      "data/vendors.json"
    );
  }
  const hit = staticVendorsCache[slug];
  if (!hit) {
    throw new Error(`靜態檔案庫中找不到標的：${slug}`);
  }
  return hit;
}

export async function refreshVendor(
  slug: string,
  opts?: { manual_text?: string; model?: string; force?: boolean }
): Promise<{
  ok: boolean;
  unchanged_hash: boolean;
  cost_usd: number;
  message?: string;
  vendor: VendorDetail;
  diff_event?: ChangeEvent | null;
}> {
  if (staticModeDetected) {
    throw new Error("目前為靜態展示模式（GitHub Pages），請於本機啟動 PriceRadar 伺服器以執行即時巡檢。");
  }
  return handleJson(
    await fetch(`/api/vendor/${encodeURIComponent(slug)}/refresh`, {
      method: "POST",
      headers: buildHeaders(),
      body: JSON.stringify(opts || {}),
    })
  );
}

export async function inspectPricing(payload: {
  url?: string;
  raw_text?: string;
  vendor_name?: string;
  category?: string;
  tagline?: string;
  model?: string;
  save_to_watchlist?: boolean;
}): Promise<{
  ok: boolean;
  vendor_name: string;
  snapshot: PricingSnapshot;
  saved_slug: string | null;
  diff_event: ChangeEvent | null;
  usage: { total_cost_usd: number };
}> {
  if (staticModeDetected) {
    throw new Error("目前為靜態展示模式（GitHub Pages），請於本機啟動 PriceRadar 伺服器以使用即貼即拆。");
  }
  return handleJson(
    await fetch("/api/inspect", {
      method: "POST",
      headers: buildHeaders(),
      body: JSON.stringify(payload),
    })
  );
}

export async function deleteVendor(slug: string): Promise<{ ok: boolean }> {
  if (staticModeDetected) {
    throw new Error("靜態展示模式不支援刪除監控標的。");
  }
  return handleJson(
    await fetch(`/api/vendor/${encodeURIComponent(slug)}`, {
      method: "DELETE",
      headers: buildHeaders(),
    })
  );
}

export interface RadarEnPack {
  updated_at: string;
  vendors: Record<string, string>;
  changes: Record<string, { headline_en: string; summary_en: string; impact_en: string }>;
  report?: {
    title_zh: string;
    title_en: string;
    takeaways: Array<{ metric: string; title_zh: string; title_en: string; body_zh: string; body_en: string }>;
  };
}

export async function fetchRadarEn(): Promise<RadarEnPack | null> {
  try {
    return await fetchStaticJson<RadarEnPack>("data/radar_en.json");
  } catch {
    return null;
  }
}

export async function fetchWeeklyBrief(): Promise<{ filename: string; markdown: string }> {
  if (!staticModeDetected) {
    try {
      const res = await fetch("/api/export/brief");
      const ctype = res.headers.get("content-type") || "";
      if (res.ok && ctype.includes("application/json")) {
        return (await res.json()) as { filename: string; markdown: string };
      }
    } catch {
      // Fall through to static mode
    }
    staticModeDetected = true;
  }
  return fetchStaticJson<{ filename: string; markdown: string }>("data/brief.json");
}
