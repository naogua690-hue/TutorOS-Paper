import { filterMediaForAudience } from "../../../packages/paper-core/src/filter";
import { audienceNames } from "../../../packages/paper-core/src/paperDisplay";
import { Book } from "./Book"
import { knownQuestionScore, computeNumbering, resolveQuestionScore, resolvePassageBlanks } from "../../../packages/paper-core/src/numbering";
import type {
  Audience,
  MediaItem,
  PaperDocument,
  PrintPreset,
  PrintProfile,
} from "../../../contracts/types";
import { getSubjectLabel } from "../constants";
import {
  isBinaryTfOptions,
  isPassageInlineBlankOnly,
  isTrueFalseQuestion,
  normalizeTrueFalseStem,
} from "../../../packages/paper-core/src/constants";
import { MathText } from "./MathText";
import { AssetImage } from "./AssetImage";

interface PreviewProps {
  compact: boolean;
  doc: PaperDocument;
  isDirty: boolean;
  audience: Audience;
  onAudienceChange: (a: Audience) => void;
  mode: "content" | "print";
  onModeChange: (m: "content" | "print") => void;
  onProfileChange: (p: PrintProfile) => void;
  onSaveAndRefreshPdf: () => void;
  saving: boolean;
  pdfUrl: string | null;
  pdfLoading: boolean;
  pdfError: string | null;
}

import {captionOnly,type RenderLayer} from "../../../packages/paper-core/src/overlay";
export function renderMedia(media: MediaItem[]) {
  if (!media || media.length === 0) return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8, margin: "8px 0" }}>
      {media.map((m, idx) => {
        if (m.type === "image") {
          return (
            <div key={m.asset_id + ":" + idx} className="preview-figure">
              <AssetImage
                assetId={m.asset_id}
                alt={captionOnly(m.alt) || "题图"}
                overlay={(m as {overlay?:RenderLayer}).overlay}
                className="preview-figure-img"
                style={{
                  maxWidth: "100%",
                  maxHeight: 260,
                  height: "auto",
                  objectFit: "contain",
                  borderRadius: 4,
                  border: "1px solid var(--border)",
                }}
              />
            </div>
          );
        }
        return (
          <table key={idx} className="preview-table">
            <tbody>
              {m.rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {row.map((cell, cIdx) => (
                    <td key={cIdx}>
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
  compact,
  doc,
  isDirty,
  audience,
  onAudienceChange,
  mode,
  onModeChange,
  onProfileChange,
  onSaveAndRefreshPdf,
  saving,
  pdfUrl,
  pdfLoading,
  pdfError,
}: PreviewProps) {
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
            className={`seg-btn ${audience === "teacher" ? "active" : ""}`}
            onClick={() => onAudienceChange("teacher")}
          >
            教师版
          </button>
          <button
            type="button"
            className={`seg-btn ${audience === "teacher_quick" ? "active" : ""}`}
            onClick={() => onAudienceChange("teacher_quick")}
          >
            简答版
          </button>
        </div>

        <small className="audienceHint">{audience === "student" ? "不含答案与解析" : audience === "teacher" ? "含答案与解析" : "仅含答案，不含解析"}</small>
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

        <label className="checkbox-inline">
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

      </div>

      <div className="pane-scroll preview-canvas">
        {mode === "content" ? (
          <PaperSheet doc={doc} audience={audience} />
        ) : (
          <div style={{ height: "100%", display: "flex", flexDirection: "column", gap: 10 }}>
            {isDirty && (
              <div className="stale-banner">
                <span>保存修改后可以查看最新排版。</span>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={saving || pdfLoading}
                  onClick={onSaveAndRefreshPdf}
                >
                  {saving ? "保存中..." : "保存并刷新 PDF"}
                </button>
              </div>
            )}
            {pdfLoading && <div className="muted">正在准备打印预览…</div>}
            {pdfError && <div className="issue-item error">{pdfError}</div>}
            {pdfUrl ? (
              !isDirty && !pdfLoading && !pdfError && <Book compact={compact} key={pdfUrl} doc={doc} audience={audience} url={pdfUrl}/>
            ) : (
              !pdfLoading &&
              !pdfError && (
                <div className="empty-paper-hint">
                  <div className="empty-paper-title">尚未生成打印预览</div>
                  <p className="muted">保存后即可查看实际分页。</p>
                </div>
              )
            )}
          </div>
        )}
      </div>
    </>
  );
}

export function PaperSheet({
  doc,
  audience,
  highlightedId,
}: Pick<PreviewProps, "doc" | "audience"> & { highlightedId?: string | null }) {
  const isTeacher = audience === "teacher" || audience === "teacher_quick";
  const isFullTeacher = audience === "teacher";
  const isTwoCol = doc.meta.print_profile.preset === "b4_2";
  const { questionCount: count, totalScore, sections } = computeNumbering(doc);
  const incompleteScores = doc.sections.map(sec => sec.groups.some(g =>
    g.questions.some(q => knownQuestionScore(q, sec) === null)));
  let qCounter = 0;

  const audienceBadgeText = audienceNames[audience];

  return (
    <div
      className={`paper-sheet ${doc.meta.print_profile.show_binding_line ? "binding-line" : ""} ${isTwoCol ? "b4-two-col" : ""}`}
    >
      {doc.meta.print_profile.show_binding_line && (
        <div className="binding-strip" aria-hidden="true">
          装 订 线 内 请 勿 答 题
        </div>
      )}

      <div className="paper-header">
        <h1 className="paper-title">{doc.meta.title || "未命名试卷"}</h1>
        <div className="paper-meta-line">
          <span>学科：{getSubjectLabel(doc.meta.subject_id)}</span>
          {doc.meta.grade && <span>年级：{doc.meta.grade}</span>}
          {doc.meta.minutes && <span>时长：{doc.meta.minutes} 分钟</span>}
          {totalScore > 0 && <span>{incompleteScores.some(Boolean) ? "已知分值" : "满分"}：{totalScore} 分</span>}
          <span>共 {count} 题</span>
          <span className={`edition-tag ${isTeacher ? "teacher" : "student"}`}>
            {audienceBadgeText}
          </span>
        </div>
      </div>

      {doc.sections.length === 0 ? (
        <div className="empty-paper-hint">
          <div className="empty-paper-title">试卷画布已就绪</div>
          <p className="muted">
            导入或添加题目后，可在这里核对排版。
          </p>
        </div>
      ) : (
        <div className={`paper-body ${isTwoCol ? "two-columns" : ""}`}>
          {doc.sections.map((sec, sIdx) => (
            <div
              key={sec.id}
              data-entity-id={sec.id}
              className={`preview-section${highlightedId === sec.id ? " is-highlighted" : ""}`}
            >
              <div className="preview-section-title">
                {sections[sIdx].displayHeading}
                {(() => {
                  if (incompleteScores[sIdx]) return "";
                const secScores = sec.groups.flatMap((g) =>
                    g.questions.map((q) => resolveQuestionScore(q, sec))
                  );
                  const isUniform =
                    secScores.length > 1 &&
                    secScores.every((s) => s === secScores[0]) &&
                    secScores[0] > 0;
                  if (isUniform) {
                    return `（每小题 ${secScores[0]} 分，共 ${sections[sIdx].totalScore} 分）`;
                  }
                  if (sections[sIdx].totalScore > 0) {
                    return `（共 ${sections[sIdx].totalScore} 分）`;
                  }
                  return typeof sec.score_each === "number" && sec.score_each > 0
                    ? `（每小题 ${sec.score_each} 分）`
                    : "";
                })()}
              </div>
              {sec.student_direction && (
                <div className="preview-direction">
                  <MathText text={sec.student_direction} />
                </div>
              )}

              {sec.groups.map((grp) => (
                <div
                  key={grp.id}
                  data-entity-id={grp.id}
                  className={`preview-group${highlightedId === grp.id ? " is-highlighted" : ""}`}
                >
                  {grp.passage_body && (
                    <div className="preview-passage">
                      <MathText text={resolvePassageBlanks(grp.passage_body, sec.section_type, qCounter + 1, grp.questions.length)} />
                    </div>
                  )}
                  {grp.word_bank && grp.word_bank.length > 0 && (
                    <div className="preview-word-bank">
                      <strong>词库：</strong>
                      {grp.word_bank.map((w, wi) => (
                        <span key={wi} className="word-chip">
                          {w}
                        </span>
                      ))}
                    </div>
                  )}
                  {grp.task_options && grp.task_options.length > 0 && (
                    <div className="preview-task-options">
                      <strong>任务选项：</strong>
                      <div style={{ marginTop: 4 }}>
                        {grp.task_options.map((t, ti) => (
                          <div key={ti}>
                            <MathText text={t} />
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {renderMedia(filterMediaForAudience(grp.media, audience))}

                  {grp.questions.map((q) => {
                    qCounter += 1;
                    if (
                      !isTeacher &&
                      grp.passage_body &&
                      ["translation", "grammar", "word_bank"].includes(sec.section_type) &&
                      isPassageInlineBlankOnly(q)
                    ) {
                      return null;
                    }
                    const isTf = isTrueFalseQuestion(q, sec.section_type);
                    const displayStem = !isTeacher && isTf ? normalizeTrueFalseStem(q.stem) : q.stem;
                    const displayOptions = isTf && isBinaryTfOptions(q.options) ? [] : q.options;
                    const pts = resolveQuestionScore(q, sec);
                    const defaultAnswerLines =
                      sec.section_type === "solution"
                        ? 4
                        : sec.section_type === "writing"
                          ? 8
                          : 0;
                    const resolvedAnswerLines =
                      typeof q.answer_lines === "number"
                        ? q.answer_lines
                        : defaultAnswerLines;
                    return (
                      <div
                        key={q.id}
                        data-entity-id={q.id}
                        className={`preview-question${highlightedId === q.id ? " is-highlighted" : ""}`}
                      >
                        <div className="preview-stem">
                          <strong>{qCounter}. </strong>
                          {typeof pts === "number" && pts > 0 && (
                            <span className="muted">({pts}分) </span>
                          )}
                          <MathText text={displayStem} />
                        </div>

                        {renderMedia(filterMediaForAudience(q.media, audience))}

                        {displayOptions.length > 0 && (
                          <div className="preview-options">
                            {displayOptions.map((opt) => (
                              <div key={opt.key}>
                                <strong>{opt.key}. </strong>
                                <MathText text={opt.text} />
                              </div>
                            ))}
                          </div>
                        )}

                        {q.subparts.length > 0 && (
                          <div className="preview-subparts">
                            {q.subparts.map((sp, spIdx) => (
                              <div key={sp.id} style={{ marginBottom: 4 }}>
                                <span>({spIdx + 1}) </span>
                                {typeof sp.points_value === "number" && sp.points_value > 0 && (
                                  <span className="muted">({sp.points_value}分) </span>
                                )}
                                <MathText text={sp.stem} />
                                {renderMedia(filterMediaForAudience(sp.media, audience))}
                                {isTeacher && sp.answers.length > 0 && (
                                  <div className="preview-subpart-answer">
                                    答案：<MathText text={sp.answers.join("；")} />
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        )}

                        {!isTeacher && resolvedAnswerLines > 0 && (
                          <div className="answer-lines-box" style={{ marginTop: 6 }}>
                            {Array.from({ length: resolvedAnswerLines }).map((_, lIdx) => (
                              <div key={lIdx} className="answer-line" />
                            ))}
                          </div>
                        )}

                        {isTeacher && (
                          <div className="teacher-box">
                            <div>
                              <strong>答案：</strong>
                              {q.answers.length > 0 ? (
                                <MathText text={q.answers.join("；")} />
                              ) : (
                                <span style={{ color: "var(--danger)" }}>缺答案</span>
                              )}
                            </div>
                            {isFullTeacher && q.explanation && (
                              <div style={{ marginTop: 3 }}>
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
      )}
    </div>
  );
}
