import { audienceNames } from "../../../packages/paper-core/src/paperDisplay";
import type { Audience, ExportFormat, PrintPreset } from "../../../contracts/types";

interface ExportBarProps {
  audience: Audience;
  preset: PrintPreset;
  disabled: boolean;
  exporting: ExportFormat | null;
  printing?: boolean;
  offlineMode?: boolean;
  compact?: boolean;
  onCompactChange?: (next: boolean) => void;
  onPrint?: () => void;
  onExport: (format: ExportFormat) => void;
}

export function ExportBar({
  audience,
  preset,
  disabled,
  exporting,
  printing = false,
  offlineMode = false,
  compact = false,
  onCompactChange,
  onPrint,
  onExport,
}: ExportBarProps) {
  const audienceLabel = audienceNames[audience];
  const presetLabel = preset === "b4_2" ? "B4 双栏" : "A4 单栏";
  const offlineTitle = offlineMode
    ? "当前为离线简排模式；完整印刷排版（作文格、精准分页、专业图表）请使用电脑桌面端"
    : undefined;

  return (
    <footer className="export-bar">
      <div className="topbar-group">
        <button
          type="button"
          className="btn"
          disabled={disabled || exporting !== null || printing}
          title={offlineTitle}
          onClick={() => onExport("word")}
        >
          {exporting === "word"
            ? "正在导出 Word..."
            : offlineMode
              ? `下载${audienceLabel} Word（离线简排）`
              : `下载${audienceLabel} Word`}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={disabled || exporting !== null || printing}
          title={offlineTitle}
          onClick={() => onExport("pdf")}
        >
          {exporting === "pdf"
            ? "正在导出 PDF..."
            : offlineMode
              ? `打印 / 存 PDF（离线简排）`
              : `下载${audienceLabel} PDF`}
        </button>
        {!offlineMode && onPrint && (
          <button
            type="button"
            className="btn"
            disabled={disabled || exporting !== null || printing}
            onClick={onPrint}
          >
            {printing ? "正在准备打印..." : "打印"}
          </button>
        )}
        {onCompactChange && (
          <label
            className="muted"
            style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer", userSelect: "none" }}
            title="收紧页边距和行距，方便把略微跨页的练习压成一页打印（主观题保留最低书写空间）"
          >
            <input
              type="checkbox"
              checked={compact}
              disabled={disabled || exporting !== null || printing}
              onChange={(e) => onCompactChange(e.target.checked)}
            />
            <span>紧凑省纸</span>
          </label>
        )}
        {disabled && (
          <span className="muted">保存当前修改后即可导出成品</span>
        )}
      </div>
      <div className="export-meta">
        <span>{audienceLabel}</span>
        <span>·</span>
        <span>{presetLabel}</span>
        {offlineMode && (
          <>
            <span>·</span>
            <span title={offlineTitle}>离线简排（完整排版请用桌面端）</span>
          </>
        )}
      </div>
    </footer>
  );
}
