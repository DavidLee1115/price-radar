import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import * as OpenCC from "opencc-js";

export type Locale = "zh-Hant" | "zh-Hans" | "en";

const EN_UI_MAP: Record<string, string> = {
  "價變雷達": "PriceRadar",
  "價變雷達 · PriceRadar": "PriceRadar · 2024-2026 Global SaaS Pricing Almanac",
  "AI 開發與 SaaS 公開定價監控局 · 只賣可核對的改價證據與歷史快照": "Global SaaS Pricing Intelligence · Verified Wayback Machine Diffs & Verbatim Evidence",
  "全球 SaaS 與 AI 開發工具定價年鑑（2024–2026）": "2024–2026 Global SaaS & AI Dev Tools Pricing Almanac",
  "以公開定價頁實時快照對照 Wayback Machine 歷史存檔，逐檔標記漲跌幅度、免費版收緊與計費模式轉型。每條結論皆附原文片段與來源連結，正文指紋不變絕不重跑模型。":
    "Comparing live public pricing pages against 2024–2025 Wayback Machine archives across 231 global SaaS tools. Every price hike, free-tier cut, and shift to credits is backed by source URLs and verbatim quotes.",
  "匯出每週簡報": "Export Markdown Brief",
  "監控產品": "Tracked SaaS",
  "偵測實質改價": "Verified Changes",
  "漲價／縮免費": "Hikes / Free Cuts",
  "存檔快照總數": "Total Snapshots",
  "SHA-256 防重跑": "SHA-256 Deduplicated",
  "改價情報流": "Change Feed",
  "橫向定價矩陣": "Pricing Matrix",
  "即貼即拆實驗台": "Live Inspector",
  "全部分類": "All Categories",
  "全部異動": "All Changes",
  "調漲價格": "Price Increase",
  "收緊免費版": "Free Tier Cut",
  "計費轉型": "Billing Shift",
  "計費模式轉型": "Billing Shift",
  "方案重整": "Tier Restructure",
  "配額異動": "Quota Change",
  "配額與條款異動": "Quota Change",
  "降價優惠": "Price Decrease",
  "高關注": "High Alert",
  "採購與續約備忘：": "Buyer & Renewal Takeaway: ",
  "歷史快照出處": "Wayback Archive",
  "最新定價原頁": "Latest Pricing",
  "收合紅綠方案 Diff": "Hide Plan Diff",
  "完整歷史檔案": "Full History",
  "搜尋產品、方案或關鍵字（如 credits、Pro、漲價）...": "Search vendor, plan, credits, or price hike...",
  "AI 編程與代理": "AI Coding & Agents",
  "AI 應用與語音": "AI Apps & Voice",
  "雲端部署與資料庫": "Cloud & Databases",
  "認證郵件與觀測": "Auth, Email & Obs.",
  "設計協作與效率": "Design & Productivity",
  "自動化與開發者 API": "Automation & APIs",
  "行銷銷售與客服": "GTM, CRM & Support",
  "安全與工程基礎設施": "Security & Dev Infra",
};

const STORAGE_KEY = "price-radar-locale";
const convToHans = OpenCC.Converter({ from: "tw", to: "cn" });
const convToHant = OpenCC.Converter({ from: "cn", to: "tw" });

const hansCache = new Map<string, string>();
const hantCache = new Map<string, string>();

function toHans(text: string): string {
  if (!text) return text;
  const hit = hansCache.get(text);
  if (hit !== undefined) return hit;
  const out = convToHans(text)
    .replaceAll("列印", "打印")
    .replaceAll("匯入", "导入")
    .replaceAll("匯出", "导出")
    .replaceAll("檔案", "文件")
    .replaceAll("軟體", "软件")
    .replaceAll("網路", "网络");
  if (hansCache.size < 20000) hansCache.set(text, out);
  return out;
}

function toHant(text: string): string {
  if (!text) return text;
  const hit = hantCache.get(text);
  if (hit !== undefined) return hit;
  const out = convToHant(text);
  if (hantCache.size < 20000) hantCache.set(text, out);
  return out;
}

interface LocaleContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (text: string) => string;
}

const LocaleContext = createContext<LocaleContextValue | null>(null);

function getInitialLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "zh-Hans" || saved === "zh-Hant" || saved === "en") return saved;
  } catch {
    // ignore
  }
  return "zh-Hant";
}

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(getInitialLocale);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const t = useCallback(
    (text: string) => {
      if (locale === "en") return EN_UI_MAP[text] ?? text;
      return locale === "zh-Hans" ? toHans(text) : toHant(text);
    },
    [locale]
  );

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = t("價變雷達 · PriceRadar");
  }, [locale, t]);

  const value = useMemo(() => ({ locale, setLocale, t }), [locale, setLocale, t]);
  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale(): LocaleContextValue {
  const ctx = useContext(LocaleContext);
  if (!ctx) throw new Error("useLocale must be used inside LocaleProvider");
  return ctx;
}
