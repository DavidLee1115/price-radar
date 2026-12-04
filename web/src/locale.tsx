import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import * as OpenCC from "opencc-js";

export type Locale = "zh-Hant" | "zh-Hans" | "en";

const EN_UI_MAP: Record<string, string> = {
  "對比":"Compare", "產品":"Product", "分類":"Category", "計費模式":"Billing model", "免費版":"Free tier",
  "入門付費價":"Entry price", "方案數":"Plans", "年繳折扣":"Annual billing", "近期改價狀態":"Latest interval", "操作":"Actions",
  "僅看有免費版":"Free tier available", "有":"Yes", "無":"No", "關閉":"Close", "開啟官方定價頁":"Official pricing",
  "改價偵測與紅綠方案 Diff":"Flagged comparisons", "快照時間軸檔案":"Dated snapshots",
  "實時快照":"Web capture", "歷史存檔":"Archive", "核對快照原頁":"Open source",
  "舊版原文引證":"Earlier excerpt", "新版原文引證":"Later excerpt", "詳見原頁":"See source", "清空對照":"Clear selection",
  "複製 Markdown":"Copy Markdown",
  "每週垂直 SaaS 改價簡報（Markdown）":"Weekly pricing brief (Chinese, Markdown)",
  "點擊下方表格左側核取框即可自由加減競品":"Select up to four vendors below.",
  "可直接貼至電子報、Slack、Notion 或技術社群發布":"The date range refers to newly indexed comparisons.",
  "用量計費":"Usage", "點數額度包":"Credits", "席位訂閱制":"Per seat", "固定月費":"Flat monthly fee",
  "分級訂閱制":"Tiered subscription", "席位＋用量":"Seat and usage", "未標明":"Unspecified",
  "價變雷達 · PriceRadar — 公開定價快照與歷史改價核對工具":"PriceRadar · Historical pricing archive",
  "歷史價格請核對當期來源，現行價格請以廠商結帳頁為準。":"Check the dated source for historical prices and the vendor’s checkout for current prices.",
  "價變雷達": "PriceRadar",
  "價變雷達 · PriceRadar": "PriceRadar · 2024-2026 Global SaaS Pricing Almanac",
  "開發工具與 SaaS 定價歷史資料庫": "Historical pricing for SaaS and developer tools",
  "全球 SaaS 與 AI 開發工具定價年鑑（2024–2026）": "SaaS & developer tool pricing archive, 2024–2026",
  "每個區間比較同一產品相鄰兩次快照，同一產品可以出現多次。請用兩期來源核對方案、幣別與付款週期。": "Each interval compares consecutive captures of one product. A product can appear in several intervals. Check both sources for the plan, currency and billing cycle. Detailed notes and the brief are in Chinese.",
  "Wayback Machine 日期為頁面存檔日，廠商的生效日可能不同。模型標記疑似變動，約 10 個案例經人工核對原頁。歡迎透過 Issues 指正。": "Wayback Machine dates show when pages were captured. Vendor effective dates may differ. A model flags changes. About 10 examples were hand-checked against the source pages. Corrections welcome via Issues.",
  "發現資料有誤？請提交 Issue": "Found a wrong entry? Open an issue",
  "候選異動區間": "Flagged intervals",
  "此快照的產品或價格資訊不足，無法使用。": "This capture does not establish the product or its pricing.",
  "前期來源": "Earlier source", "後期來源": "Later source", "（未定位到原文）": "Source wording unavailable",
  "缺少可比較區間": "No eligible interval", "模型未標記異動": "No change flagged",
  "匯出每週簡報": "Export Markdown Brief",
  "收錄產品": "Products in the archive",
  "疑似漲價或縮減免費版": "Possible price rises or free tier cuts",
  "收錄快照": "Captures in the archive",
  "含歷史存檔與直接抓取": "Wayback and direct captures",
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
      if (locale === "en") {
        if (EN_UI_MAP[text]) return EN_UI_MAP[text];
        return text.replace(/^展開紅綠方案 Diff（(\d+) 檔位）$/, "Show plan diff ($1)")
          .replace(/^並排方案對照（已選 (\d+) \/ 4 家）$/, "Compare $1 of 4 vendors")
          .replace(/^全部分類 \((\d+)\)$/, "All categories ($1)")
          .replace(/^顯示模型未標記異動的區間（(\d+)）$/, "Include intervals with no change flagged ($1)")
          .replace(/^選擇對比 /, "Compare ").replace(/^下載 /, "Download ");
      }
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
