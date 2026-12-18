import type {
  Audience,
  MediaItem,
  PaperDocument,
  PrintPreset,
  PrintProfile,
} from "../../../contracts/types";
import { MathText } from "./MathText";

interface PreviewProps {
  doc: PaperDocument;
  isDirty: boolean;
  audience: Audience;
  onAudienceChange: (a: Audience) => void;
  mode: "content" | "print";
  onModeChange: (m: "content" | "print") => void;
  onProfileChange: (p: PrintProfile) => void;
  pdfUrl: string | null;
  pdfLoading: boolean;
  pdfError: string | null;
  pdfStale: boolean;
}

function renderMedia(media: MediaItem[]) {
  if (!media || media.length === 0) return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, margin: "8px 0" }}>
      {media.map((m, idx) => {
        if (m.type === "image") {
          return (
            <div key={idx}>
              <img
                src={`/api/assets/${m.asset_id}`}
                alt={m.alt || "题图"}
                style={{ maxWidth: "100%", maxHeight: 280, borderRadius: 4, border: "1px solid var(--border)" }}
              />
            </div>
          );
        }
        return (
          <table
            key={idx}
            style={{
              borderCollapse: "collapse",
              width: "100%",
              fontSize: 13,
            }}
          >
            <tbody>
              {m.rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {row.map((cell, cIdx) => (
                    <td
                      key={cIdx}
                      style={{
                        border: "1px solid var(--border-strong)",
                        padding: "4px 8px",
                      }}
                    >
                      <MathText text={cell} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        );
      })}
    </div>
  );
}

export function Preview({
  doc,
  isDirty,
  audience,
  onAudienceChange,
  mode,
  onModeChange,
  onProfileChange,
  pdfUrl,
  pdfLoading,
  pdfError,
  pdfStale,
}: PreviewProps) {
  const isTeacher = audience === "teacher" || audience === "teacher_quick";
  let qCounter = 0;

  return (
    <>
      <div className="preview-toolbar">
        <div className="seg-group" role="group" aria-label="受众切换">
          <button
            type="button"
            className={`seg-btn ${audience === "student" ? "active" : ""}`}
            onClick={() => onAudienceChange("student")}
          >
            学生卷
          </button>
          <button
            type="button"
            className={`seg-btn ${isTeacher ? "active" : ""}`}
            onClick={() => onAudienceChange("teacher")}
          >
            教师版
          </button>
        </div>

        <div className="seg-group" role="group" aria-label="预览模式">
          <button
            type="button"
            className={`seg-btn ${mode === "content" ? "active" : ""}`}
            onClick={() => onModeChange("content")}
          >
            内容预览
          </button>
          <button
            type="button"
            className={`seg-btn ${mode === "print" ? "active" : ""}`}
            onClick={() => onModeChange("print")}
          >
            打印预览
          </button>
        </div>

        <select
          className="select"
          aria-label="版式"
          value={doc.meta.print_profile.preset}
          onChange={(e) =>
            onProfileChange({
              ...doc.meta.print_profile,
              preset: e.target.value as PrintPreset,
            })
          }
        >
          <option value="a4_1">A4 单栏</option>
          <option value="b4_2">B4 双栏</option>
        </select>

        <label style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12, cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={doc.meta.print_profile.show_binding_line}
            onChange={(e) =>
              onProfileChange({
                ...doc.meta.print_profile,
                show_binding_line: e.target.checked,
              })
            }
          />
          密封线
        </label>

        {isDirty && <span className="badge badge-dirty">未保存预览</span>}
      </div>

      <div className="pane-scroll">
        {mode === "content" ? (
          <div className={`paper-sheet ${doc.meta.print_profile.show_binding_line ? "binding-line" : ""}`}>
            <div className="paper-header">
              <h1 className="paper-title">{doc.meta.title || "未命名试卷"}</h1>
              <div className="muted">
                学科：{doc.meta.subject_id}
                {doc.meta.grade ? ` · 年级：${doc.meta.grade}` : ""}
                {doc.meta.minutes ? ` · 时长：${doc.meta.minutes} 分钟` : ""}
                {isTeacher ? " · 【教师版】" : " · 【学生卷】"}
              </div>
            </div>

            {doc.sections.length === 0 && (
              <div className="muted" style={{ textAlign: "center", padding: "32px 0" }}>
                暂无大题，请在左侧粘贴识别或新增大题。
              </div>
            )}

            {doc.sections.map((sec, sIdx) => (
              <div key={sec.id} style={{ marginBottom: 20 }}>
                <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 4 }}>
                  {sec.title || `第 ${sIdx + 1} 大题`}
                  {typeof sec.score_each === "number" && sec.score_each > 0
                    ? `（每题 ${sec.score_each} 分）`
                    : ""}
                </div>
                {sec.student_direction && (
                  <div className="muted" style={{ marginBottom: 8 }}>
                    <MathText text={sec.student_direction} />
                  </div>
                )}

                {sec.groups.map((grp) => (
                  <div key={grp.id} style={{ marginBottom: 12 }}>
                    {grp.passage_body && (
                      <div
                        style={{
                          background: "#f8f9fb",
                          borderLeft: "3px solid var(--border-strong)",
                          padding: "8px 12px",
                          marginBottom: 8,
                        }}
                      >
                        <MathText text={grp.passage_body} />
                      </div>
                    )}
                    {grp.word_bank && grp.word_bank.length > 0 && (
                      <div style={{ marginBottom: 6, fontSize: 13 }}>
                        <strong>词库：</strong>
                        {grp.word_bank.join(" / ")}
                      </div>
                    )}
                    {grp.task_options && grp.task_options.length > 0 && (
                      <div style={{ marginBottom: 6, fontSize: 13 }}>
                        <strong>任务选项：</strong>
                        {grp.task_options.join(" | ")}
                      </div>
                    )}
                    {renderMedia(grp.media)}

                    {grp.questions.map((q) => {
                      qCounter += 1;
                      const pts = q.points_value ?? sec.score_each;
                      return (
                        <div key={q.id} style={{ marginBottom: 12 }}>
                          <div>
                            <strong>{qCounter}. </strong>
                            {typeof pts === "number" && pts > 0 && (
                              <span className="muted">({pts}分) </span>
                            )}
                            <MathText text={q.stem} />
                          </div>

                          {renderMedia(q.media)}

                          {q.options.length > 0 && (
                            <div
                              style={{
                                display: "grid",
                                gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                                gap: "4px 12px",
                                marginTop: 4,
                                paddingLeft: 16,
                              }}
                            >
                              {q.options.map((opt) => (
                                <div key={opt.key}>
                                  <strong>{opt.key}. </strong>
                                  <MathText text={opt.text} />
                                </div>
                              ))}
                            </div>
                          )}

                          {q.subparts.length > 0 && (
                            <div style={{ paddingLeft: 18, marginTop: 6 }}>
                              {q.subparts.map((sp, spIdx) => (
                                <div key={sp.id} style={{ marginBottom: 4 }}>
                                  <span>({spIdx + 1}) </span>
                                  <MathText text={sp.stem} />
                                  {renderMedia(sp.media)}
                                  {isTeacher && sp.answers.length > 0 && (
                                    <div style={{ color: "var(--success)", fontSize: 12 }}>
                                      答案：{sp.answers.join("；")}
                                    </div>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}

                          {!isTeacher && typeof q.answer_lines === "number" && q.answer_lines > 0 && (
                            <div style={{ marginTop: 6 }}>
                              {Array.from({ length: q.answer_lines }).map((_, lIdx) => (
                                <div
                                  key={lIdx}
                                  style={{
                                    borderBottom: "1px solid #d0d5dd",
                                    height: 20,
                                  }}
                                />
                              ))}
                            </div>
                          )}

                          {isTeacher && (
                            <div
                              style={{
                                marginTop: 6,
                                padding: "6px 10px",
                                background: "var(--success-bg)",
                                borderRadius: 4,
                                fontSize: 12,
                              }}
                            >
                              <div>
                                <strong>答案：</strong>
                                {q.answers.length > 0 ? (
                                  <MathText text={q.answers.join("；")} />
                                ) : (
                                  <span style={{ color: "var(--danger)" }}>缺答案</span>
                                )}
                              </div>
                              {q.explanation && (
                                <div style={{ marginTop: 2 }}>
                                  <strong>解析：</strong>
                                  <MathText text={q.explanation} />
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            ))}
          </div>
        ) : (
          <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 8 }}>
            {(isDirty || pdfStale) && (
              <div className="issue-item warning">
                当前有未保存修改或版式变更，打印预览已标旧，请先点击顶部「保存」以刷新 PDF 预览。
              </div>
            )}
            {pdfLoading && <div className="muted">正在生成打印预览 PDF...</div>}
            {pdfError && <div className="issue-item error">{pdfError}</div>}
            {pdfUrl ? (
              <iframe className="pdf-frame" src={pdfUrl} title="打印预览 PDF" />
            ) : (
              !pdfLoading &&
              !pdfError && (
                <div className="muted" style={{ padding: 24, textAlign: "center" }}>
                  保存试卷后将自动生成打印预览 PDF。
                </div>
              )
            )}
          </div>
        )}
      </div>
    </>
  );
}
