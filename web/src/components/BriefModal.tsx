import { useState } from "react";
import { useLocale } from "../locale";

interface BriefModalProps {
  open: boolean;
  filename: string;
  markdown: string;
  onClose: () => void;
}

export function BriefModal({ open, filename, markdown, onClose }: BriefModalProps) {
  const { t } = useLocale();
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const localizedMd = t(markdown);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(localizedMd);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore
    }
  };

  const handleDownload = () => {
    const blob = new Blob([localizedMd], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <h3>{t("每週垂直 SaaS 改價簡報（Markdown）")}</h3>
            <p className="muted-inline">{t("可直接貼至電子報、Slack、Notion 或技術社群發布")}</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            ✕
          </button>
        </div>
        <pre className="brief-pre">{localizedMd}</pre>
        <div className="modal-foot">
          <button type="button" className="btn btn-secondary" onClick={handleCopy}>
            {copied ? t("已複製全文 ✓") : t("複製 Markdown")}
          </button>
          <button type="button" className="btn btn-primary" onClick={handleDownload}>
            {t(`下載 ${filename}`)}
          </button>
        </div>
      </div>
    </div>
  );
}
