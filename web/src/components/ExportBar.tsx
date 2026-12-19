import type { Audience, ExportFormat, PrintPreset } from "../../../contracts/types";

interface ExportBarProps {
  audience: Audience;
  preset: PrintPreset;
  revision: number;
  disabled: boolean;
  exporting: ExportFormat | null;
  onExport: (format: ExportFormat) => void;
}

export function ExportBar({
  audience,
  preset,
  revision,
  disabled,
  exporting,
  onExport,
}: ExportBarProps) {
  const audienceLabel =
    audience === "student"
      ? "学生卷"
      : audience === "teacher_quick"
        ? "教师简答版"
        : "教师版";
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
          {exporting === "word" ? "正在导出 Word..." : "导出 Word"}
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={disabled || exporting !== null}
          onClick={() => onExport("pdf")}
        >
          {exporting === "pdf" ? "正在导出 PDF..." : "导出 PDF"}
        </button>
        {disabled && (
          <span className="muted">保存当前修改后即可导出成品</span>
        )}
      </div>
      <div className="export-meta">
        <span>{audienceLabel}</span>
        <span>·</span>
        <span>{presetLabel}</span>
        <span>·</span>
        <span>版本 {revision}</span>
      </div>
    </footer>
  );
}
