import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import * as OpenCC from "opencc-js";

export type Locale = "zh-Hant" | "zh-Hans";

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
    if (saved === "zh-Hans" || saved === "zh-Hant") return saved;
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
    (text: string) => (locale === "zh-Hans" ? toHans(text) : toHant(text)),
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
