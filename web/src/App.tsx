import { useCallback, useEffect, useState } from "react";
import {
  fetchHealth,
  localToolsEnabled,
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
  const local = !!health && localToolsEnabled();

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
            RebuttalAtlas
          </a>
          <a href="https://davidlee1115.github.io/price-radar/" style={{ color: "#141923", textDecoration: "underline", fontWeight: 700 }}>
            PriceRadar
          </a>
          <a href="https://davidlee1115.github.io/privacy-radar/" style={{ color: "#4e5664", textDecoration: "none", fontWeight: 600 }}>
            PrivacyRadar
          </a>
          <span>Indie Atlas · Preview</span>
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
                {t("開發工具與 SaaS 定價歷史資料庫")}
              </p>
            </div>
          </div>

          <div className="masthead-tools">
            {local && <select
              className="model-select mono"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              aria-label={t("選擇 AI 抽取模型")}
            >
              <option value="gpt-6.1-terra">gpt-6.1-terra</option>
              <option value="gpt-6-luna">gpt-6-luna (經濟)</option>
            </select>}

            <button type="button" className="btn btn-secondary btn-sm" onClick={handleOpenBrief}>
              {t("匯出每週簡報")}
            </button>

            {local && <button
              type="button"
              className={`btn btn-ghost btn-sm ${hasByok ? "btn-key-active" : ""}`}
              onClick={() => setShowKeyModal(true)}
            >
              {hasByok
                ? t("BYOK 已啟用")
                : health?.has_server_key
                ? t("金鑰設定")
                : t("填入 API Key")}
            </button>}

            {local && health && (
              <div className="cost-pill mono" title={t("依本機費率表估算的累計 API 費用")}>
                ≈ US${health.session_total_usd.toFixed(4)}
              </div>
            )}

            <a className="btn btn-ghost btn-sm" href="https://github.com/DavidLee1115/price-radar">GitHub ★ {locale === "en" ? "Star" : "加星"}</a>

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
              PRICING ARCHIVE ·{" "}
              {radar?.updated_at ? `UPDATED ${radar.updated_at.slice(0, 10)}` : "ARCHIVE"}
            </div>
            <h2>{t(radar?.vertical_title || "AI 開發與獨立開發者 SaaS 基礎設施")}</h2>
            <p>
              {t(
                "每個區間比較同一產品相鄰兩次快照，同一產品可以出現多次。請用兩期來源核對方案、幣別與付款週期。"
              )}
            </p>
            <p><small>{t("Wayback Machine 日期為頁面存檔日，廠商的生效日可能不同。模型標記疑似變動，約 10 個案例經人工核對原頁。歡迎透過 Issues 指正。")}</small></p>
          </div>

          {radar && stats && (
            <div className="kpi-strip">
              <div className="kpi-card">
                <span className="kpi-label">{t("收錄產品")}</span>
                <strong className="kpi-val mono">{stats.tracked_vendors}</strong>
                <span className="kpi-sub">{locale === "en" ? `${stats.vendors_with_history} with multiple captures` : t(`${stats.vendors_with_history} 項有多份快照`)}</span>
              </div>
              <div className="kpi-card kpi-alert">
                <span className="kpi-label">{t("候選異動區間")}</span>
                <strong className="kpi-val mono">{stats.material_changes}</strong>
                <span className="kpi-sub">{locale === "en" ? `out of ${radar.changes.length} published intervals` : t(`共收錄 ${radar.changes.length} 個比較區間`)}</span>
              </div>
              <div className="kpi-card kpi-shift">
                <span className="kpi-label">{t("疑似漲價或縮減免費版")}</span>
                <strong className="kpi-val mono">
                  {stats.price_increases + stats.free_tier_cuts}
                </strong>
                <span className="kpi-sub">{locale === "en" ? `${stats.price_increases} price increases, ${stats.free_tier_cuts} free-tier cuts` : t(`${stats.price_increases} 個區間漲價，${stats.free_tier_cuts} 個區間縮減免費版`)}</span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">{t("收錄快照")}</span>
                <strong className="kpi-val mono">{stats.total_snapshots}</strong>
                <span className="kpi-sub">{t("含歷史存檔與直接抓取")}</span>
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
          {local && <button
            type="button"
            role="tab"
            aria-selected={tab === "inspector"}
            className={`nav-tab ${tab === "inspector" ? "active" : ""}`}
            onClick={() => setTab("inspector")}
          >
            {t("即貼即拆實驗台")}
            <span className="tab-pill">{t("＋追蹤新目標")}</span>
          </button>}
        </nav>

        {error && <div className="alert alert-error">{t(error)}</div>}
        {loading && <div className="empty-card">{t("正在讀取定價快照與改價情報庫...")}</div>}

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
            {t("歷史價格請核對當期來源，現行價格請以廠商結帳頁為準。")}
          </span>
          <a href="https://github.com/DavidLee1115/price-radar/issues">{t("發現資料有誤？請提交 Issue")}</a>
        </div>
      </footer>

      <VendorDrawer
        slug={selectedSlug}
        model={model}
        local={local}
        english={radarEn}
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
                ? t("本機伺服器已載入 .env 金鑰，可直接使用；若想切換為個人金鑰，可於下方填入（僅在此頁開啟期間有效）。")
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
