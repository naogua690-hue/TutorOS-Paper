import type { Audience, ExportFormat } from "../../../contracts/types";

interface ExportBarProps {
  audience: Audience;
  revision: number;
  disabled: boolean;
  exporting: ExportFormat | null;
  onExport: (format: ExportFormat) => void;
}

export function ExportBar({
  audience,
  revision,
  disabled,
  exporting,
  onExport,
}: ExportBarProps) {
  const audienceLabel = audience === "student" ? "学生卷" : "教师版";

  return (
    <footer className="export-bar">
      <div className="topbar-group">
        <button
          type="button"
          className="btn"
          disabled={disabled || exporting !== null}
          onClick={() => onExport("word")}
        >
          {exporting === "word" ? "正在导出 Word..." : "下载当前版 Word"}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={disabled || exporting !== null}
          onClick={() => onExport("pdf")}
        >
          {exporting === "pdf" ? "正在导出 PDF..." : "下载当前版 PDF"}
        </button>
        {disabled && (
          <span className="muted">请先保存当前修改后再下载</span>
        )}
      </div>
      <div className="muted" style={{ fontWeight: 600 }}>
        {audienceLabel} · r{revision}
      </div>
    </footer>
  );
}
