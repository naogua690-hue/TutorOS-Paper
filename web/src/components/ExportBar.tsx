import { audienceNames } from "../../../packages/paper-core/src/paperDisplay";
import type { Audience, ExportFormat, PrintPreset } from "../../../contracts/types";

interface ExportBarProps {
  audience: Audience;
  preset: PrintPreset;
  disabled: boolean;
  exporting: ExportFormat | null;
  compact?: boolean;
  onCompactChange?: (next: boolean) => void;
  onExport: (format: ExportFormat) => void;
}

export function ExportBar({
  audience,
  preset,
  disabled,
  exporting,
  compact = false,
  onCompactChange,
  onExport,
}: ExportBarProps) {
  const audienceLabel = audienceNames[audience];
  const presetLabel = preset === "b4_2" ? "B4 双栏" : "A4 单栏";

  return (
    <footer className="export-bar">
      <div className="topbar-group">
        <button
          type="button"
          className="btn"
          disabled={disabled || exporting !== null}
          onClick={() => onExport("word")}
        >
          {exporting === "word" ? "正在导出 Word..." : `下载${audienceLabel} Word`}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={disabled || exporting !== null}
          onClick={() => onExport("pdf")}
        >
          {exporting === "pdf" ? "正在导出 PDF..." : `下载${audienceLabel} PDF`}
        </button>
        {onCompactChange && (
          <label
            className="muted"
            style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer", userSelect: "none" }}
            title="收紧页边距和行距，方便把略微跨页的练习压成一页打印"
          >
            <input
              type="checkbox"
              checked={compact}
              disabled={disabled || exporting !== null}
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
      </div>
    </footer>
  );
}
