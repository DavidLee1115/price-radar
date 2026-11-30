import { useEffect, useState } from "react";
import { deleteVendor, fetchVendorDetail, refreshVendor, type RadarEnPack } from "../api";
import { useLocale } from "../locale";
import {
  BILLING_MODEL_LABELS,
  CHANGE_TYPE_META,
  TIER_ACTION_META,
  type ChangeEvent,
  type VendorDetail,
} from "../types";

interface VendorDrawerProps {
  local: boolean;
  english?: RadarEnPack | null;
  slug: string | null;
  model: string;
  onClose: () => void;
  onMutated: () => void;
}

export function VendorDrawer({ slug, model, local, english, onClose, onMutated }: VendorDrawerProps) {
  const { locale, t } = useLocale();
  const [vendor, setVendor] = useState<VendorDetail | null>(null);
  const [changes, setChanges] = useState<ChangeEvent[]>([]);
  const [selectedSnapIdx, setSelectedSnapIdx] = useState<number>(0);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showManualPaste, setShowManualPaste] = useState(false);
  const [manualText, setManualText] = useState("");

  useEffect(() => {
    if (!slug) return;
    let active = true;
    setVendor(null);
    setLoading(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setShowManualPaste(false);
    setManualText("");

    fetchVendorDetail(slug)
      .then((res) => {
        if (!active) return;
        setVendor(res.vendor);
        setChanges(res.changes);
        setSelectedSnapIdx(Math.max(0, res.vendor.snapshots.length - 1));
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  if (!slug) return null;

  const handleRefresh = async (useManual: boolean) => {
    if (!vendor) return;
    setRefreshing(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await refreshVendor(vendor.slug, {
        model,
        manual_text: useManual ? manualText : undefined,
      });
      setVendor(res.vendor);
      setSelectedSnapIdx(Math.max(0, res.vendor.snapshots.length - 1));
      if (res.unchanged_hash) {
        setStatusMsg(res.message || t("定價頁指紋無變化，已跳過 AI 抽取（花費 US$0）"));
      } else {
        setStatusMsg(
          t(
            `已寫入新快照並完成比對（本次花費 US$${res.cost_usd.toFixed(4)}）${
              res.diff_event?.has_material_change ? " — 偵測到實質異動！" : " — 方案無實質變動"
            }`
          )
        );
        const reloaded = await fetchVendorDetail(vendor.slug);
        setChanges(reloaded.changes);
        setShowManualPaste(false);
        setManualText("");
      }
      onMutated();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshing(false);
    }
  };

  const handleDelete = async () => {
    if (!vendor) return;
    if (!window.confirm(t(`確定移除自訂監控標的「${vendor.name}」與其所有快照？`))) return;
    try {
      await deleteVendor(vendor.slug);
      onMutated();
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const currentSnap = vendor?.snapshots[selectedSnapIdx] || null;

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-top">
          <div>
            {vendor ? (
              <>
                <div className="drawer-title-row">
                  <h2>{vendor.name}</h2>
                  <span className="cat-tag">{t(vendor.category)}</span>
                </div>
                <p className="drawer-sub">{locale === "en" && english?.vendors[vendor.slug] || t(vendor.tagline)}</p>
              </>
            ) : (
              <h2>{t("載入檔案中...")}</h2>
            )}
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            ✕ {t("關閉")}
          </button>
        </div>

        {loading && <div className="drawer-loading">{t("讀取歷史快照與改價紀錄中...")}</div>}
        {errorMsg && <div className="alert alert-error">{t(errorMsg)}</div>}
        {statusMsg && <div className="alert alert-ok">{t(statusMsg)}</div>}

        {vendor && !loading && (
          <div className="drawer-body">
            <div className="drawer-toolbar">
              <a
                href={vendor.pricing_url}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary btn-sm"
              >
                {t("開啟官方定價頁")} ↗
              </a>
              {local && <><button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={refreshing}
                onClick={() => handleRefresh(false)}
              >
                {refreshing ? t("巡檢抓取中...") : t("立即重抓巡檢（指紋防重跑）")}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowManualPaste(!showManualPaste)}
              >
                {t("貼上新版文本手動比對")}
              </button>
              </>}
              {local && vendor.is_custom && (
                <button
                  type="button"
                  className="btn btn-danger-ghost btn-sm"
                  onClick={handleDelete}
                >
                  {t("移除")}
                </button>
              )}
            </div>

            {showManualPaste && (
              <div className="manual-paste-box">
                <label className="field-label">
                  {t("貼上此產品最新的定價頁純文字（適合遇到防爬或想預演改價對比時使用）")}
                </label>
                <textarea
                  rows={5}
                  value={manualText}
                  onChange={(e) => setManualText(e.target.value)}
                  placeholder={t("例如：Free $0/mo ... Pro $29/mo (up from $20) ...")}
                />
                <div className="manual-paste-actions">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={refreshing || !manualText.trim()}
                    onClick={() => handleRefresh(true)}
                  >
                    {refreshing ? t("抽取與比對中...") : t("抽取新快照並計算紅綠 Diff")}
                  </button>
                </div>
              </div>
            )}

            {changes.length > 0 && (
              <div className="drawer-section">
                <h3 className="drawer-sec-title">{t("改價偵測與紅綠方案 Diff")}</h3>
                {changes.map((ch) => {
                  const translated = locale === "en" ? english?.changes[ch.id] : null;
                  const meta = CHANGE_TYPE_META[ch.change_type] || CHANGE_TYPE_META.no_change;
                  return (
                    <div key={ch.id} className="drawer-change-box">
                      <div className="drawer-change-head">
                        <span className={`badge badge-${meta.tone}`}>{t(meta.label)}</span>
                        <span className="mono muted-inline">
                          {ch.from_date} → {ch.to_date}
                        </span>
                      </div>
                      <h4 className="drawer-change-headline">{translated?.headline_en || t(ch.headline)}</h4>
                      <p className="change-summary">{translated?.summary_en || t(ch.summary)}</p>
                      <div className="buyer-impact">
                        <strong>{t("續約建議：")}</strong>
                        <span>{translated?.impact_en || t(ch.impact_for_buyers)}</span>
                      </div>
                      <div className="drawer-diff-list">
                        {ch.tier_diffs.map((td, idx) => {
                          const act = TIER_ACTION_META[td.action] || TIER_ACTION_META.unchanged;
                          return (
                            <div key={idx} className={`tier-diff-row diff-${act.tone}`}>
                              <div className="tier-diff-top">
                                <div className="tier-diff-title">
                                  <span className={`badge badge-sm badge-${act.tone}`}>
                                    {t(act.label)}
                                  </span>
                                  <strong>{td.plan_name}</strong>
                                </div>
                                <div className="tier-diff-prices mono">
                                  <span className="price-old">{td.old_price_display}</span>
                                  <span className="arrow">→</span>
                                  <span className="price-new">{td.new_price_display}</span>
                                </div>
                              </div>
                              <p className="tier-diff-detail">{t(td.detail)}</p>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="drawer-section">
              <div className="snap-header-row">
                <h3 className="drawer-sec-title">{t("快照時間軸檔案")}</h3>
                <div className="pill-group">
                  {vendor.snapshots.map((s, idx) => (
                    <button
                      key={s.id}
                      type="button"
                      className={`pill pill-sm ${selectedSnapIdx === idx ? "active" : ""}`}
                      onClick={() => setSelectedSnapIdx(idx)}
                    >
                      {s.captured_at.slice(0, 10)} ·{" "}
                      {s.source_type === "wayback"
                        ? t("歷史存檔")
                        : s.source_type === "manual_paste"
                        ? t("手動貼入")
                        : t("實時快照")}
                    </button>
                  ))}
                </div>
              </div>

              {currentSnap && (
                <div className="snapshot-view">
                  <div className="snap-meta-bar">
                    <span>
                      <strong>{t("計費模式：")}</strong>
                      {t(BILLING_MODEL_LABELS[currentSnap.billing_model] || "—")}
                    </span>
                    <span>
                      <strong>{t("年繳優惠：")}</strong>
                      {t(currentSnap.annual_discount_note || "未標明")}
                    </span>
                    <span className="mono">
                      <strong>SHA:</strong> {currentSnap.content_hash.slice(0, 10)}
                    </span>
                    <a href={currentSnap.source_url} target="_blank" rel="noreferrer">
                      {t("核對快照原頁")} ↗
                    </a>
                  </div>

                  {currentSnap.usable === false && <p>{t("此快照的產品或價格資訊不足，無法使用。")}</p>}
                  <p className="snap-summary">{t(currentSnap.page_summary)}</p>

                  <div className="plan-cards-grid">
                    {currentSnap.plans.map((p, i) => (
                      <div key={`${p.name}-${i}`} className="plan-card">
                        <div className="plan-card-head">
                          <strong>{p.name}</strong>
                          <span className="plan-role">{p.tier_role}</span>
                        </div>
                        <div className="plan-price mono">{p.price_display}</div>
                        <div className="plan-unit">{t(p.unit)}</div>
                        {p.key_limits.length > 0 && (
                          <div className="plan-list-block">
                            <div className="plan-list-label">{t("核心額度與限制")}</div>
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
          </div>
        )}
      </aside>
    </div>
  );
}
