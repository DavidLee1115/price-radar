import { useCallback, useEffect, useState } from "react";
import {
  fetchHealth,
  fetchRadar,
  fetchRadarEn,
  fetchWeeklyBrief,
  getStoredByok,
  setStoredByok,
  type RadarEnPack,
} from "./api";
import { BriefModal } from "./components/BriefModal";
import { ChangeFeed } from "./components/ChangeFeed";
import { LiveInspector } from "./components/LiveInspector";
import { PricingMatrix } from "./components/PricingMatrix";
import { VendorDrawer } from "./components/VendorDrawer";
import { useLocale } from "./locale";
import type { HealthInfo, RadarPayload } from "./types";

type ActiveTab = "feed" | "matrix" | "inspector";

export default function App() {
  const { locale, setLocale, t } = useLocale();
  const [tab, setTab] = useState<ActiveTab>("feed");
  const [radar, setRadar] = useState<RadarPayload | null>(null);
  const [radarEn, setRadarEn] = useState<RadarEnPack | null>(null);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [model, setModel] = useState<string>("gpt-6.1-terra");

  // BYOK modal
  const [showKeyModal, setShowKeyModal] = useState(false);
  const [byokInput, setByokInput] = useState(getStoredByok());
  const [hasByok, setHasByok] = useState(!!getStoredByok());

  // Weekly brief modal
  const [briefState, setBriefState] = useState<{
    open: boolean;
    filename: string;
    markdown: string;
  }>({ open: false, filename: "price-radar-brief.md", markdown: "" });

  const loadAll = useCallback(async () => {
    try {
      const [r, h, en] = await Promise.all([fetchRadar(), fetchHealth(), fetchRadarEn()]);
      setRadar(r);
      setHealth(h);
      setRadarEn(en);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleOpenBrief = async () => {
    try {
      const res = await fetchWeeklyBrief();
      setBriefState({ open: true, filename: res.filename, markdown: res.markdown });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSaveByok = (e: React.FormEvent) => {
    e.preventDefault();
    setStoredByok(byokInput);
    setHasByok(!!byokInput.trim());
    setShowKeyModal(false);
  };

  const stats = radar?.stats;

  return (
    <div className="app-shell">
      <nav
        aria-label="Open Data Series"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 10,
          flexWrap: "wrap",
          padding: "7px 20px",
          background: "#f2ede2",
          borderBottom: "1px solid #dfd7c6",
          fontSize: 12,
        }}
      >
        <span className="mono" style={{ fontWeight: 700, letterSpacing: "0.06em" }}>
          OPEN DATA SERIES
        </span>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
          <a href="https://davidlee1115.github.io/rebuttal-atlas/" style={{ color: "#4e5664", textDecoration: "none", fontWeight: 600 }}>
            RebuttalAtlas (18.5k ICLR)
          </a>
          <a href="https://davidlee1115.github.io/price-radar/" style={{ color: "#141923", textDecoration: "underline", fontWeight: 700 }}>
            PriceRadar (231 SaaS)
          </a>
          <a href="https://davidlee1115.github.io/privacy-radar/" style={{ color: "#4e5664", textDecoration: "none", fontWeight: 600 }}>
            PrivacyRadar (216 Audits)
          </a>
          <a href="https://github.com/DavidLee1115/indie-atlas" target="_blank" rel="noreferrer" style={{ color: "#4e5664", textDecoration: "none", fontWeight: 600 }}>
            Indie Atlas (3.8k)
          </a>
        </div>
      </nav>

      <header className="masthead">
        <div className="masthead-inner">
          <div className="brand">
            <div className="brand-mark" aria-hidden="true">
              <span>PR</span>
            </div>
            <div>
              <div className="brand-title-row">
                <h1>{t("價變雷達")}</h1>
                <span className="brand-en mono">PriceRadar</span>
              </div>
              <p className="brand-sub">
                {t("AI 開發與 SaaS 公開定價監控局 · 只賣可核對的改價證據與歷史快照")}
              </p>
            </div>
          </div>

          <div className="masthead-tools">
            <select
              className="model-select mono"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              aria-label={t("選擇 AI 抽取模型")}
            >
              <option value="gpt-6.1-terra">gpt-6.1-terra</option>
              <option value="gpt-6-luna">gpt-6-luna (經濟)</option>
            </select>

            <button type="button" className="btn btn-secondary btn-sm" onClick={handleOpenBrief}>
              {t("匯出每週簡報")}
            </button>

            <button
              type="button"
              className={`btn btn-ghost btn-sm ${hasByok ? "btn-key-active" : ""}`}
              onClick={() => setShowKeyModal(true)}
            >
              {hasByok
                ? t("BYOK 已啟用")
                : health?.has_server_key
                ? t("金鑰設定")
                : t("填入 API Key")}
            </button>

            {health && (
              <div className="cost-pill mono" title={t("本機累計 OpenAI API 實際花費")}>
                API US${health.session_total_usd.toFixed(4)}
              </div>
            )}

            <div className="locale-switch" role="group" aria-label="Language switch">
              <button
                type="button"
                className={locale === "zh-Hant" ? "active" : ""}
                onClick={() => setLocale("zh-Hant")}
              >
                繁
              </button>
              <span className="sep">|</span>
              <button
                type="button"
                className={locale === "zh-Hans" ? "active" : ""}
                onClick={() => setLocale("zh-Hans")}
              >
                简
              </button>
              <span className="sep">|</span>
              <button
                type="button"
                className={locale === "en" ? "active" : ""}
                onClick={() => setLocale("en")}
              >
                EN
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="main-container">
        <section className="hero-banner">
          <div className="hero-copy">
            <div className="issue-kicker mono">
              VERTICAL SAAS PRICING INTELLIGENCE ·{" "}
              {radar?.updated_at ? `UPDATED ${radar.updated_at.slice(0, 10)}` : "LIVE ARCHIVE"}
            </div>
            <h2>{t(radar?.vertical_title || "AI 開發與獨立開發者 SaaS 基礎設施")}</h2>
            <p>
              {t(
                "以公開定價頁實時快照對照 Wayback Machine 歷史存檔，逐檔標記漲跌幅度、免費版收緊與計費模式轉型。每條結論皆附原文片段與來源連結，正文指紋不變絕不重跑模型。"
              )}
            </p>
          </div>

          {stats && (
            <div className="kpi-strip">
              <div className="kpi-card">
                <span className="kpi-label">{t("監控產品")}</span>
                <strong className="kpi-val mono">{stats.tracked_vendors}</strong>
                <span className="kpi-sub">{t(`${stats.vendors_with_history} 家含歷史雙期`)}</span>
              </div>
              <div className="kpi-card kpi-alert">
                <span className="kpi-label">{t("偵測實質改價")}</span>
                <strong className="kpi-val mono">{stats.material_changes}</strong>
                <span className="kpi-sub">{t(`${stats.high_alerts} 起高關注警報`)}</span>
              </div>
              <div className="kpi-card kpi-shift">
                <span className="kpi-label">{t("漲價／縮免費")}</span>
                <strong className="kpi-val mono">
                  {stats.price_increases + stats.free_tier_cuts}
                </strong>
                <span className="kpi-sub">{t(`${stats.model_shifts} 起計費轉型`)}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">{t("存檔快照總數")}</span>
                <strong className="kpi-val mono">{stats.total_snapshots}</strong>
                <span className="kpi-sub">{t("SHA-256 防重跑")}</span>
              </div>
            </div>
          )}
        </section>

        <nav className="primary-nav" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "feed"}
            className={`nav-tab ${tab === "feed" ? "active" : ""}`}
            onClick={() => setTab("feed")}
          >
            {t("改價情報流")}
            {stats && <span className="tab-count mono">{stats.material_changes}</span>}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "matrix"}
            className={`nav-tab ${tab === "matrix" ? "active" : ""}`}
            onClick={() => setTab("matrix")}
          >
            {t("橫向定價矩陣")}
            {stats && <span className="tab-count mono">{stats.tracked_vendors}</span>}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "inspector"}
            className={`nav-tab ${tab === "inspector" ? "active" : ""}`}
            onClick={() => setTab("inspector")}
          >
            {t("即貼即拆實驗台")}
            <span className="tab-pill">{t("＋追蹤新目標")}</span>
          </button>
        </nav>

        {error && <div className="alert alert-error">{t(error)}</div>}
        {loading && <div className="empty-card">{t("正在讀取定價快照與改價情報庫...")}</div>}

        {radarEn?.report && tab === "feed" && (
          <section
            style={{
              background: "#fff",
              border: "1px solid #e2dac9",
              borderRadius: 10,
              padding: "16px 20px",
              marginBottom: 18,
            }}
          >
            <div className="mono" style={{ fontSize: 11, letterSpacing: "0.08em", color: "#68707d", marginBottom: 4 }}>
              2024–2026 EXECUTIVE PRICING FINDINGS
            </div>
            <h3 style={{ margin: "0 0 12px", fontSize: 18 }}>
              {locale === "en" ? radarEn.report.title_en : t(radarEn.report.title_zh)}
            </h3>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))",
                gap: 12,
              }}
            >
              {radarEn.report.takeaways.map((tk, idx) => (
                <div
                  key={idx}
                  style={{
                    background: "#faf8f3",
                    border: "1px solid #e7e0d2",
                    borderLeft: "3px solid #c0392b",
                    borderRadius: 6,
                    padding: "11px 13px",
                  }}
                >
                  <div className="mono" style={{ fontWeight: 800, fontSize: 15, color: "#b4332a", marginBottom: 3 }}>
                    {tk.metric}
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 3 }}>
                    {locale === "en" ? tk.title_en : t(tk.title_zh)}
                  </div>
                  <div style={{ fontSize: 12.5, color: "#555d6b", lineHeight: 1.5 }}>
                    {locale === "en" ? tk.body_en : t(tk.body_zh)}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {!loading && radar && tab === "feed" && (
          <ChangeFeed
            changes={radar.changes}
            categories={radar.categories}
            enMap={radarEn?.changes}
            onSelectVendor={(slug) => setSelectedSlug(slug)}
          />
        )}

        {!loading && radar && tab === "matrix" && (
          <PricingMatrix
            vendors={radar.vendors}
            categories={radar.categories}
            enVendors={radarEn?.vendors}
            onSelectVendor={(slug) => setSelectedSlug(slug)}
          />
        )}

        {!loading && radar && tab === "inspector" && (
          <LiveInspector
            categories={radar.categories}
            model={model}
            onSaved={() => {
              loadAll();
            }}
          />
        )}
      </main>

      <footer className="site-footer">
        <div className="footer-inner">
          <span>{t("價變雷達 · PriceRadar — 公開定價快照與歷史改價核對工具")}</span>
          <span className="muted-inline">
            {t("所有價格皆附官方定價頁或 Wayback Machine 原始連結，正式採購請以廠商結帳頁為準。")}
          </span>
        </div>
      </footer>

      <VendorDrawer
        slug={selectedSlug}
        model={model}
        onClose={() => setSelectedSlug(null)}
        onMutated={loadAll}
      />

      <BriefModal
        open={briefState.open}
        filename={briefState.filename}
        markdown={briefState.markdown}
        onClose={() => setBriefState((prev) => ({ ...prev, open: false }))}
      />

      {showKeyModal && (
        <div className="modal-backdrop" onClick={() => setShowKeyModal(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>{t("OpenAI API 金鑰設定（BYOK）")}</h3>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowKeyModal(false)}
              >
                ✕
              </button>
            </div>
            <p className="modal-desc">
              {health?.has_server_key
                ? t("本機伺服器已載入 .env 金鑰，可直接使用；若想切換為個人金鑰，可於下方填入（僅存於瀏覽器 localStorage）。")
                : t("伺服器尚未偵測到 OPENAI_API_KEY，請填入你的 OpenAI 金鑰以啟用即時拆解與巡檢比對。")}
            </p>
            <form onSubmit={handleSaveByok} className="inspector-form">
              <label className="field-label">OpenAI API Key</label>
              <input
                type="password"
                value={byokInput}
                onChange={(e) => setByokInput(e.target.value)}
                placeholder="sk-..."
              />
              <div className="modal-foot">
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    setByokInput("");
                    setStoredByok("");
                    setHasByok(false);
                    setShowKeyModal(false);
                  }}
                >
                  {t("清除自帶金鑰")}
                </button>
                <button type="submit" className="btn btn-primary">
                  {t("儲存設定")}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
