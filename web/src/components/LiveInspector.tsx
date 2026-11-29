import { useState } from "react";
import { inspectPricing } from "../api";
import { useLocale } from "../locale";
import {
  BILLING_MODEL_LABELS,
  CHANGE_TYPE_META,
  type ChangeEvent,
  type PricingSnapshot,
} from "../types";

interface LiveInspectorProps {
  categories: string[];
  model: string;
  onSaved: (slug: string) => void;
}

const SAMPLE_PRICING_TEXT = `Acme DevCloud Pricing (Updated Nov 2026)
Save 20% with annual billing.

Hobby — $0 / month
- 1 user included
- 100 GB bandwidth / month
- 3 active preview deployments
- Community support

Pro — $24 / user / month ($19 billed annually)
- 1 TB bandwidth included ($40 per extra 100 GB)
- Unlimited preview deployments
- 500 AI build minutes / month
- Password-protected previews

Scale — $69 / user / month ($55 billed annually)
- 3 TB bandwidth included
- SAML SSO & Audit Logs
- 2,500 AI build minutes / month
- 99.95% SLA`;

export function LiveInspector({ categories, model, onSaved }: LiveInspectorProps) {
  const { t } = useLocale();
  const [mode, setMode] = useState<"url" | "paste">("url");
  const [url, setUrl] = useState("");
  const [rawText, setRawText] = useState("");
  const [vendorName, setVendorName] = useState("");
  const [category, setCategory] = useState(categories[0] || "自訂追蹤");
  const [saveToWatchlist, setSaveToWatchlist] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    vendor_name: string;
    snapshot: PricingSnapshot;
    saved_slug: string | null;
    diff_event: ChangeEvent | null;
    cost: number;
  } | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await inspectPricing({
        url: mode === "url" ? url : url || undefined,
        raw_text: mode === "paste" ? rawText : undefined,
        vendor_name: vendorName || undefined,
        category,
        model,
        save_to_watchlist: saveToWatchlist,
      });
      setResult({
        vendor_name: res.vendor_name,
        snapshot: res.snapshot,
        saved_slug: res.saved_slug,
        diff_event: res.diff_event,
        cost: res.usage.total_cost_usd,
      });
      if (res.saved_slug) {
        onSaved(res.saved_slug);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="section-block inspector-grid">
      <div className="inspector-form-card">
        <div className="inspector-head">
          <h2>{t("即貼即拆實驗台")}</h2>
          <p>
            {t(
              "輸入任意公開 SaaS 定價頁網址，或直接貼上頁面全文。引擎會用 Structured Outputs 抽取標準化方案表、原文引證與核心配額，並可一鍵加入雷達追蹤名單。"
            )}
          </p>
        </div>

        <div className="mode-tabs">
          <button
            type="button"
            className={`mode-tab ${mode === "url" ? "active" : ""}`}
            onClick={() => setMode("url")}
          >
            {t("公開網址即時抓取")}
          </button>
          <button
            type="button"
            className={`mode-tab ${mode === "paste" ? "active" : ""}`}
            onClick={() => setMode("paste")}
          >
            {t("直接貼上定價頁文字（繞過防爬）")}
          </button>
        </div>

        <form onSubmit={handleSubmit} className="inspector-form">
          <div className="form-row-2">
            <div>
              <label className="field-label">{t("產品名稱（選填，留空自動辨識）")}</label>
              <input
                type="text"
                value={vendorName}
                onChange={(e) => setVendorName(e.target.value)}
                placeholder={t("例如：Fly.io、Clerk、Notion...")}
              />
            </div>
            <div>
              <label className="field-label">{t("歸屬賽道分類")}</label>
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                {categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {t(cat)}
                  </option>
                ))}
                <option value="自訂追蹤">{t("自訂追蹤")}</option>
              </select>
            </div>
          </div>

          {mode === "url" ? (
            <div>
              <label className="field-label">{t("公開定價頁網址")}</label>
              <input
                type="url"
                required
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://example.com/pricing"
              />
            </div>
          ) : (
            <div>
              <div className="label-with-action">
                <label className="field-label">{t("貼上定價頁文字內容")}</label>
                <button
                  type="button"
                  className="text-action"
                  onClick={() => {
                    setVendorName("Acme DevCloud");
                    setRawText(SAMPLE_PRICING_TEXT);
                  }}
                >
                  {t("填入測試範例")}
                </button>
              </div>
              <textarea
                rows={9}
                required
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder={t("全選複製任何 SaaS 定價頁文字貼在這裡...")}
              />
            </div>
          )}

          <label className="inline-toggle">
            <input
              type="checkbox"
              checked={saveToWatchlist}
              onChange={(e) => setSaveToWatchlist(e.target.checked)}
            />
            <span>{t("同步寫入本機監控名單（若已存在同名產品，將自動計算紅綠改價 Diff）")}</span>
          </label>

          {error && <div className="alert alert-error">{t(error)}</div>}

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? t(`正在以 ${model} 結構化抽取方案...`) : t("開始拆解定價結構")}
          </button>
        </form>
      </div>

      <div className="inspector-result-card">
        {!result ? (
          <div className="empty-result">
            <div className="empty-badge mono">STRUCTURED PRICING EXTRACTOR</div>
            <h3>{t("等待拆解目標")}</h3>
            <p>
              {t(
                "支援自動識別月付／年付折算價、計費單位、免費額度、隱藏用量限制與原文引證。平均單頁分析花費僅約 US$0.004 – US$0.009。"
              )}
            </p>
          </div>
        ) : (
          <div className="result-content">
            <div className="result-head">
              <div>
                <h3>{result.vendor_name}</h3>
                <span className="muted-inline">
                  {t(BILLING_MODEL_LABELS[result.snapshot.billing_model] || result.snapshot.billing_model)} ·{" "}
                  {t(result.snapshot.annual_discount_note || "詳見方案細節")}
                </span>
              </div>
              <div className="cost-badge mono">US${result.cost.toFixed(4)}</div>
            </div>

            {result.saved_slug && (
              <div className="alert alert-ok">
                {t("已儲存至雷達監控資料庫！")}
                {result.diff_event && (
                  <span>
                    {" "}
                    — {t(CHANGE_TYPE_META[result.diff_event.change_type]?.label || "已完成比對")}：
                    {t(result.diff_event.headline)}
                  </span>
                )}
              </div>
            )}

            <p className="snap-summary">{t(result.snapshot.page_summary)}</p>

            <div className="plan-cards-grid">
              {result.snapshot.plans.map((p, idx) => (
                <div key={idx} className="plan-card">
                  <div className="plan-card-head">
                    <strong>{p.name}</strong>
                    <span className="plan-role">{p.tier_role}</span>
                  </div>
                  <div className="plan-price mono">{p.price_display}</div>
                  <div className="plan-unit">{t(p.unit)}</div>
                  {p.key_limits.length > 0 && (
                    <div className="plan-list-block">
                      <div className="plan-list-label">{t("關鍵配額與限制")}</div>
                      <ul>
                        {p.key_limits.map((lim, li) => (
                          <li key={li}>{t(lim)}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {p.evidence_quote && (
                    <blockquote className="plan-quote">“{p.evidence_quote}”</blockquote>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
