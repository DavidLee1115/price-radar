import { useState } from "react";
import { useLocale } from "../locale";
import {
  CHANGE_TYPE_META,
  TIER_ACTION_META,
  type ChangeEvent,
  type ChangeType,
} from "../types";

interface ChangeFeedProps {
  changes: ChangeEvent[];
  categories: string[];
  enMap?: Record<string, { headline_en: string; summary_en: string; impact_en: string }>;
  onSelectVendor: (slug: string) => void;
}

const FILTER_TYPES: Array<{ value: "all" | ChangeType; label: string }> = [
  { value: "all", label: "全部異動" },
  { value: "price_increase", label: "調漲價格" },
  { value: "free_tier_cut", label: "收緊免費版" },
  { value: "billing_model_shift", label: "計費轉型" },
  { value: "tier_restructure", label: "方案重整" },
  { value: "quota_change", label: "配額異動" },
  { value: "price_decrease", label: "降價優惠" },
];

export function ChangeFeed({ changes, categories, enMap, onSelectVendor }: ChangeFeedProps) {
  const { locale, t } = useLocale();
  const [category, setCategory] = useState<string>("all");
  const [changeType, setChangeType] = useState<"all" | ChangeType>("all");
  const [showStable, setShowStable] = useState<boolean>(false);
  const [query, setQuery] = useState<string>("");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const filtered = changes.filter((c) => {
    if (!showStable && !c.has_material_change) return false;
    if (category !== "all" && c.category !== category) return false;
    if (changeType !== "all" && c.change_type !== changeType) return false;
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      const en = enMap?.[c.id];
      const hay = `${c.vendor_name} ${c.category} ${c.headline} ${c.summary} ${c.impact_for_buyers} ${en?.headline_en || ""} ${en?.summary_en || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const stableCount = changes.filter((c) => !c.has_material_change).length;

  return (
    <section className="section-block">
      <div className="filter-panel">
        <div className="filter-row">
          <div className="pill-group" role="group" aria-label={t("依分類篩選")}>
            <button
              type="button"
              className={`pill ${category === "all" ? "active" : ""}`}
              onClick={() => setCategory("all")}
            >
              {t("全部分類")}
            </button>
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                className={`pill ${category === cat ? "active" : ""}`}
                onClick={() => setCategory(cat)}
              >
                {t(cat)}
              </button>
            ))}
          </div>

          <input
            type="search"
            className="search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("搜尋產品、方案或關鍵字（如 credits、Pro、漲價）...")}
          />
        </div>

        <div className="filter-row filter-row-secondary">
          <div className="pill-group" role="group" aria-label={t("依異動類型篩選")}>
            {FILTER_TYPES.map((ft) => (
              <button
                key={ft.value}
                type="button"
                className={`pill pill-sm ${changeType === ft.value ? "active" : ""}`}
                onClick={() => setChangeType(ft.value)}
              >
                {t(ft.label)}
              </button>
            ))}
          </div>

          {stableCount > 0 && (
            <label className="inline-toggle">
              <input
                type="checkbox"
                checked={showStable}
                onChange={(e) => setShowStable(e.target.checked)}
              />
              <span>{t(`顯示維持原價標的（${stableCount}）`)}</span>
            </label>
          )}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-card">
          <h3>{t("此篩選條件下尚無改價紀錄")}</h3>
          <p>{t("你可以切換分類、勾選顯示維持原價標的，或切到「即貼即拆」主動追蹤新的定價頁。")}</p>
        </div>
      ) : (
        <div className="change-grid">
          {filtered.map((ev) => {
            const meta = CHANGE_TYPE_META[ev.change_type] || CHANGE_TYPE_META.no_change;
            const isExpanded = !!expandedIds[ev.id];
            const activeDiffs = ev.tier_diffs.filter((d) => d.action !== "unchanged");

            return (
              <article key={ev.id} className={`change-card tone-${meta.tone}`}>
                <header className="change-card-head">
                  <div className="change-meta-left">
                    <button
                      type="button"
                      className="vendor-link-btn"
                      onClick={() => onSelectVendor(ev.vendor_slug)}
                    >
                      {ev.vendor_name}
                    </button>
                    <span className="cat-tag">{t(ev.category)}</span>
                    <span className={`badge badge-${meta.tone}`}>{t(meta.label)}</span>
                    {ev.severity === "high" && ev.has_material_change && (
                      <span className="badge badge-urgent">{t("高關注")}</span>
                    )}
                  </div>
                  <div className="change-dates mono">
                    <span>{ev.from_date}</span>
                    <span className="arrow">→</span>
                    <span>{ev.to_date}</span>
                  </div>
                </header>

                <h3 className="change-headline">
                  {locale === "en" && enMap?.[ev.id]?.headline_en ? enMap[ev.id].headline_en : t(ev.headline)}
                </h3>
                <p className="change-summary">
                  {locale === "en" && enMap?.[ev.id]?.summary_en ? enMap[ev.id].summary_en : t(ev.summary)}
                </p>

                {activeDiffs.length > 0 && (
                  <div className="delta-chips">
                    {activeDiffs.slice(0, 4).map((td, idx) => {
                      const act = TIER_ACTION_META[td.action] || TIER_ACTION_META.unchanged;
                      return (
                        <div key={`${td.plan_name}-${idx}`} className={`delta-chip chip-${act.tone}`}>
                          <span className="delta-plan">{td.plan_name}</span>
                          <span className="delta-val mono">
                            {td.old_price_display && td.old_price_display !== "—" && td.action !== "added"
                              ? `${td.old_price_display} → ${td.new_price_display}`
                              : td.new_price_display || td.old_price_display}
                          </span>
                          {typeof td.pct_change === "number" && (
                            <span className="delta-pct mono">
                              {td.pct_change > 0 ? `+${td.pct_change}%` : `${td.pct_change}%`}
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="buyer-impact">
                  <strong>{t("採購與續約備忘：")}</strong>
                  <span>
                    {locale === "en" && enMap?.[ev.id]?.impact_en ? enMap[ev.id].impact_en : t(ev.impact_for_buyers)}
                  </span>
                </div>

                <footer className="change-card-foot">
                  <div className="source-links">
                    <a href={ev.from_source_url} target="_blank" rel="noreferrer">
                      {t("歷史快照出處")} ↗
                    </a>
                    <span className="sep">·</span>
                    <a href={ev.to_source_url} target="_blank" rel="noreferrer">
                      {t("最新定價原頁")} ↗
                    </a>
                  </div>

                  <div className="card-actions">
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => toggleExpand(ev.id)}
                    >
                      {isExpanded
                        ? t("收合紅綠方案 Diff")
                        : t(`展開紅綠方案 Diff（${ev.tier_diffs.length} 檔位）`)}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onSelectVendor(ev.vendor_slug)}
                    >
                      {t("完整歷史檔案")}
                    </button>
                  </div>
                </footer>

                {isExpanded && (
                  <div className="diff-drawer">
                    {ev.tier_diffs.map((td, i) => {
                      const act = TIER_ACTION_META[td.action] || TIER_ACTION_META.unchanged;
                      return (
                        <div key={`${td.plan_name}-${i}`} className={`tier-diff-row diff-${act.tone}`}>
                          <div className="tier-diff-top">
                            <div className="tier-diff-title">
                              <span className={`badge badge-sm badge-${act.tone}`}>{t(act.label)}</span>
                              <strong>{td.plan_name}</strong>
                            </div>
                            <div className="tier-diff-prices mono">
                              <span className="price-old">{td.old_price_display || "—"}</span>
                              <span className="arrow">→</span>
                              <span className="price-new">{td.new_price_display || "—"}</span>
                              {typeof td.pct_change === "number" && (
                                <span className={`pct-tag pct-${act.tone}`}>
                                  {td.pct_change > 0 ? `+${td.pct_change}%` : `${td.pct_change}%`}
                                </span>
                              )}
                            </div>
                          </div>
                          <p className="tier-diff-detail">{t(td.detail)}</p>
                          {(td.evidence_old || td.evidence_new) && (
                            <div className="evidence-split">
                              <div className="evidence-box evidence-old">
                                <div className="evidence-label">
                                  {t("舊版原文引證")} ({ev.from_date})
                                </div>
                                <blockquote>{td.evidence_old || t("（舊版無此方案）")}</blockquote>
                              </div>
                              <div className="evidence-box evidence-new">
                                <div className="evidence-label">
                                  {t("新版原文引證")} ({ev.to_date})
                                </div>
                                <blockquote>{td.evidence_new || t("（新版已下架）")}</blockquote>
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
