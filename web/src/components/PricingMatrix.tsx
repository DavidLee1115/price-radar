import { useMemo, useState } from "react";
import { useLocale } from "../locale";
import {
  BILLING_MODEL_LABELS,
  CHANGE_TYPE_META,
  type VendorSummary,
} from "../types";

interface PricingMatrixProps {
  vendors: VendorSummary[];
  categories: string[];
  enVendors?: Record<string, string>;
  onSelectVendor: (slug: string) => void;
}

type SortKey = "name" | "entry_monthly_price" | "plan_count" | "status";

export function PricingMatrix({ vendors, categories, enVendors, onSelectVendor }: PricingMatrixProps) {
  const { locale, t } = useLocale();
  const [category, setCategory] = useState<string>("all");
  const [freeOnly, setFreeOnly] = useState<boolean>(false);
  const [sortBy, setSortBy] = useState<SortKey>("status");
  const [sortAsc, setSortAsc] = useState<boolean>(true);
  const [compareSlugs, setCompareSlugs] = useState<string[]>([]);

  const toggleCompare = (slug: string) => {
    setCompareSlugs((prev) => {
      if (prev.includes(slug)) return prev.filter((s) => s !== slug);
      if (prev.length >= 4) return prev;
      return [...prev, slug];
    });
  };

  const handleSort = (key: SortKey) => {
    if (sortBy === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortBy(key);
      setSortAsc(true);
    }
  };

  const rows = useMemo(() => {
    const filtered = vendors.filter((v) => {
      if (category !== "all" && v.category !== category) return false;
      if (freeOnly && !v.has_free_tier) return false;
      return true;
    });
    return [...filtered].sort((a, b) => {
      const dir = sortAsc ? 1 : -1;
      if (sortBy === "name") return a.name.localeCompare(b.name) * dir;
      if (sortBy === "plan_count") return (a.plan_count - b.plan_count) * dir;
      if (sortBy === "entry_monthly_price") {
        const currencyOrder = (a.currency || "").localeCompare(b.currency || "");
        if (currencyOrder !== 0) return currencyOrder;
        if (a.entry_monthly_price === null) return b.entry_monthly_price === null ? 0 : 1;
        if (b.entry_monthly_price === null) return -1;
        const av = a.entry_monthly_price ?? 99999;
        const bv = b.entry_monthly_price ?? 99999;
        return (av - bv) * dir;
      }
      // status: material changes first
      const as = a.latest_change?.has_material_change ? 0 : 1;
      const bs = b.latest_change?.has_material_change ? 0 : 1;
      if (as !== bs) return (as - bs) * dir;
      return a.name.localeCompare(b.name);
    });
  }, [vendors, category, freeOnly, sortBy, sortAsc]);

  const comparedVendors = vendors.filter((v) => compareSlugs.includes(v.slug));

  return (
    <section className="section-block">
      <div className="filter-panel">
        <div className="filter-row">
          <div className="pill-group">
            <button
              type="button"
              className={`pill ${category === "all" ? "active" : ""}`}
              onClick={() => setCategory("all")}
            >
              {t(`全部分類 (${vendors.length})`)}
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

          <label className="inline-toggle">
            <input
              type="checkbox"
              checked={freeOnly}
              onChange={(e) => setFreeOnly(e.target.checked)}
            />
            <span>{t("僅看有免費版")}</span>
          </label>
        </div>
      </div>

      {comparedVendors.length > 0 && (
        <div className="compare-tray">
          <div className="compare-tray-head">
            <div>
              <strong>{t(`並排方案對照（已選 ${comparedVendors.length} / 4 家）`)}</strong>
              <span className="muted-inline">{t("點擊下方表格左側核取框即可自由加減競品")}</span>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setCompareSlugs([])}
            >
              {t("清空對照")}
            </button>
          </div>
          <div className="compare-cols">
            {comparedVendors.map((v) => (
              <div key={v.slug} className="compare-col">
                <div className="compare-col-head">
                  <h4>{v.name}</h4>
                  <span className="cat-tag">{t(v.category)}</span>
                </div>
                <p className="compare-sub">
                  {v.billing_model ? t(BILLING_MODEL_LABELS[v.billing_model]) : "—"} ·{" "}
                  {v.annual_discount_note ? t(v.annual_discount_note) : t("詳見原頁")}
                </p>
                <div className="compare-plans">
                  {v.latest_plans.map((p, idx) => (
                    <div key={`${p.name}-${idx}`} className="compare-plan-item">
                      <div className="compare-plan-top">
                        <strong>{p.name}</strong>
                        <span className="mono">{p.price_display}</span>
                      </div>
                      {p.key_limits.length > 0 && (
                        <ul>
                          {p.key_limits.slice(0, 3).map((lim, li) => (
                            <li key={li}>{t(lim)}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="table-wrap">
        <table className="matrix-table">
          <thead>
            <tr>
              <th style={{ width: 42 }}>{t("對比")}</th>
              <th className="sortable" onClick={() => handleSort("name")}>
                {t("產品")} {sortBy === "name" ? (sortAsc ? "↑" : "↓") : ""}
              </th>
              <th>{t("分類")}</th>
              <th>{t("計費模式")}</th>
              <th>{t("免費版")}</th>
              <th className="sortable" onClick={() => handleSort("entry_monthly_price")}>
                {t("入門付費價")} {sortBy === "entry_monthly_price" ? (sortAsc ? "↑" : "↓") : ""}
              </th>
              <th className="sortable" onClick={() => handleSort("plan_count")}>
                {t("方案數")} {sortBy === "plan_count" ? (sortAsc ? "↑" : "↓") : ""}
              </th>
              <th>{t("年繳折扣")}</th>
              <th className="sortable" onClick={() => handleSort("status")}>
                {t("近期改價狀態")} {sortBy === "status" ? (sortAsc ? "↑" : "↓") : ""}
              </th>
              <th style={{ textAlign: "right" }}>{t("操作")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((v) => {
              const ch = v.latest_change;
              const chMeta =
                ch && ch.has_material_change
                  ? CHANGE_TYPE_META[ch.change_type]
                  : CHANGE_TYPE_META.no_change;
              const isChecked = compareSlugs.includes(v.slug);

              return (
                <tr key={v.slug} className={isChecked ? "row-selected" : ""}>
                  <td>
                    <input
                      type="checkbox"
                      checked={isChecked}
                      disabled={!isChecked && compareSlugs.length >= 4}
                      onChange={() => toggleCompare(v.slug)}
                      aria-label={t(`選擇對比 ${v.name}`)}
                    />
                  </td>
                  <td>
                    <button
                      type="button"
                      className="table-vendor-btn"
                      onClick={() => onSelectVendor(v.slug)}
                    >
                      <strong>{v.name}</strong>
                      <span className="table-tagline">
                        {locale === "en" && enVendors?.[v.slug] ? enVendors[v.slug] : t(v.tagline)}
                      </span>
                    </button>
                  </td>
                  <td>
                    <span className="cat-tag">{t(v.category)}</span>
                  </td>
                  <td>
                    {v.billing_model ? t(BILLING_MODEL_LABELS[v.billing_model]) : "—"}
                  </td>
                  <td>
                    {v.has_free_tier === true ? (
                      <span className="dot-yes">{t("有")}</span>
                    ) : v.has_free_tier === false ? (
                      <span className="dot-no">{t("無")}</span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="mono price-cell">{v.entry_price_display}<small style={{display:"block"}}>{v.currency || "—"} · {v.latest_date}</small></td>
                  <td className="mono">{v.plan_count}</td>
                  <td className="discount-cell">{v.annual_discount_note ? t(v.annual_discount_note) : "—"}</td>
                  <td>
                    {ch && ch.has_material_change ? (
                      <span className={`badge badge-sm badge-${chMeta.tone}`} title={t(ch.headline)}>
                        {t(chMeta.label)}
                      </span>
                    ) : ch ? (
                      <span className="badge badge-sm badge-neutral">{t("模型未標記異動")}</span>
                    ) : (
                      <span className="badge badge-sm badge-neutral">{t("缺少可比較區間")}</span>
                    )}
                  </td>
                  <td style={{ textAlign: "right" }}>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => onSelectVendor(v.slug)}
                      >
                        {t("檔案")}
                      </button>
                      <a
                        href={v.pricing_url}
                        target="_blank"
                        rel="noreferrer"
                        className="ext-link"
                        title={t("前往官方定價頁")}
                      >
                        ↗
                      </a>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
