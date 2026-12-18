import { useState } from "react";
import type {
  CheckIssue,
  MediaItem,
  OptionKey,
  PaperDocument,
  PaperSection,
  Question,
  QuestionGroup,
  QuestionPart,
} from "../../../contracts/types";
import { renderDiagram, uploadAsset } from "../api";
import { DIAGRAM_PRESETS, SECTION_TYPE_OPTIONS } from "../constants";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D", "E", "F", "G", "H"];

function uid(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 9)}`;
}

interface EditorProps {
  doc: PaperDocument;
  issues: CheckIssue[];
  highlightedId: string | null;
  onHighlight: (id: string | null) => void;
  onChange: (next: PaperDocument) => void;
}

function MediaEditorList({
  media,
  onUpdate,
}: {
  media: MediaItem[];
  onUpdate: (next: MediaItem[]) => void;
}) {
  if (!media || media.length === 0) return null;

  return (
    <div className="media-editor-list">
      {media.map((m, mIdx) => {
        if (m.type === "image") {
          return (
            <div key={mIdx} className="media-chip">
              <img
                src={`/api/assets/${m.asset_id}`}
                alt={m.alt || "题图"}
                className="media-thumb"
              />
              <div className="media-chip-meta">
                <input
                  className="input input-xs"
                  value={m.alt || ""}
                  placeholder="图片说明"
                  onChange={(e) => {
                    const next = media.map((item, idx) =>
                      idx === mIdx && item.type === "image"
                        ? { ...item, alt: e.target.value }
                        : item
                    );
                    onUpdate(next);
                  }}
                />
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  onClick={() => onUpdate(media.filter((_, idx) => idx !== mIdx))}
                >
                  移除图片
                </button>
              </div>
            </div>
          );
        }

        // Table media editor
        return (
          <div key={mIdx} className="table-editor-box">
            <div className="field-row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
              <span className="muted" style={{ fontWeight: 600 }}>
                表格 ({m.rows.length} 行 × {m.rows[0]?.length ?? 0} 列)
              </span>
              <div className="topbar-group">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const cols = m.rows[0]?.length || 3;
                    const nextRows = [...m.rows, Array.from({ length: cols }, () => "")];
                    onUpdate(
                      media.map((item, idx) =>
                        idx === mIdx ? { ...item, rows: nextRows } : item
                      )
                    );
                  }}
                >
                  + 行
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const nextRows = m.rows.map((row) => [...row, ""]);
                    onUpdate(
                      media.map((item, idx) =>
                        idx === mIdx ? { ...item, rows: nextRows } : item
                      )
                    );
                  }}
                >
                  + 列
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  onClick={() => onUpdate(media.filter((_, idx) => idx !== mIdx))}
                >
                  删表
                </button>
              </div>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="mini-edit-table">
                <tbody>
                  {m.rows.map((row, rIdx) => (
                    <tr key={rIdx}>
                      {row.map((cell, cIdx) => (
                        <td key={cIdx}>
                          <input
                            className="input input-xs"
                            style={{ width: "100%", minWidth: 64 }}
                            value={cell}
                            onChange={(e) => {
                              const nextRows = m.rows.map((r, ri) =>
                                ri === rIdx
                                  ? r.map((c, ci) => (ci === cIdx ? e.target.value : c))
                                  : r
                              );
                              onUpdate(
                                media.map((item, idx) =>
                                  idx === mIdx ? { ...item, rows: nextRows } : item
                                )
                              );
                            }}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Editor({
  doc,
  issues,
  highlightedId,
  onHighlight,
  onChange,
}: EditorProps) {
  const [showSources, setShowSources] = useState(false);
  const [diagramTargetQid, setDiagramTargetQid] = useState<string | null>(null);
  const [diagramSpecText, setDiagramSpecText] = useState(DIAGRAM_PRESETS[0].spec);
  const [diagramError, setDiagramError] = useState<string | null>(null);
  const [uploadingId, setUploadingId] = useState<string | null>(null);
  const [expandedGroupExtras, setExpandedGroupExtras] = useState<Record<string, boolean>>({});

  function jumpToEntity(issue: CheckIssue) {
    let targetId = issue.entity_id || issue.group_id;
    if (targetId && !document.getElementById(`entity-${targetId}`)) {
      for (const sec of doc.sections) {
        for (const grp of sec.groups) {
          for (const q of grp.questions) {
            if (q.subparts.some((sp) => sp.id === targetId)) {
              targetId = q.id;
              break;
            }
          }
        }
      }
      if (!document.getElementById(`entity-${targetId}`) && issue.group_id) {
        targetId = issue.group_id;
      }
    }
    if (!targetId) return;
    onHighlight(targetId);
    const el = document.getElementById(`entity-${targetId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  function updateSection(sIdx: number, updater: (s: PaperSection) => PaperSection) {
    const sections = doc.sections.map((s, i) => (i === sIdx ? updater(s) : s));
    onChange({ ...doc, sections });
  }

  function updateGroup(
    sIdx: number,
    gIdx: number,
    updater: (g: QuestionGroup) => QuestionGroup
  ) {
    updateSection(sIdx, (s) => ({
      ...s,
      groups: s.groups.map((g, j) => (j === gIdx ? updater(g) : g)),
    }));
  }

  function updateQuestion(
    sIdx: number,
    gIdx: number,
    qIdx: number,
    updater: (q: Question) => Question
  ) {
    updateGroup(sIdx, gIdx, (g) => ({
      ...g,
      questions: g.questions.map((q, k) => (k === qIdx ? updater(q) : q)),
    }));
  }

  function moveQuestion(sIdx: number, gIdx: number, qIdx: number, dir: -1 | 1) {
    updateGroup(sIdx, gIdx, (g) => {
      const next = [...g.questions];
      const target = qIdx + dir;
      if (target < 0 || target >= next.length) return g;
      [next[qIdx], next[target]] = [next[target], next[qIdx]];
      return { ...g, questions: next };
    });
  }

  function addSection() {
    const newSec: PaperSection = {
      id: uid("sec"),
      title: `第 ${doc.sections.length + 1} 大题`,
      section_type: "choice",
      student_direction: "",
      groups: [
        {
          id: uid("grp"),
          passage_body: "",
          media: [],
          questions: [
            {
              id: uid("q"),
              qtype: "single_choice",
              stem: "",
              options: [
                { key: "A", text: "" },
                { key: "B", text: "" },
                { key: "C", text: "" },
                { key: "D", text: "" },
              ],
              answers: [],
              explanation: "",
              subparts: [],
              rubric: [],
              media: [],
            },
          ],
        },
      ],
    };
    onChange({ ...doc, sections: [...doc.sections, newSec] });
  }

  function addGroup(sIdx: number) {
    const newGrp: QuestionGroup = {
      id: uid("grp"),
      passage_body: "",
      media: [],
      questions: [
        {
          id: uid("q"),
          qtype: "short_answer",
          stem: "",
          options: [],
          answers: [],
          explanation: "",
          subparts: [],
          rubric: [],
          media: [],
        },
      ],
    };
    updateSection(sIdx, (s) => ({
      ...s,
      groups: [...s.groups, newGrp],
    }));
  }

  function addQuestion(sIdx: number, gIdx: number, sectionType: string) {
    const isChoice = sectionType === "choice" || sectionType === "reading" || sectionType === "cloze";
    const newQ: Question = {
      id: uid("q"),
      qtype: isChoice ? "single_choice" : "short_answer",
      stem: "",
      options: isChoice
        ? [
            { key: "A", text: "" },
            { key: "B", text: "" },
            { key: "C", text: "" },
            { key: "D", text: "" },
          ]
        : [],
      answers: [],
      explanation: "",
      subparts: [],
      rubric: [],
      media: [],
    };
    updateGroup(sIdx, gIdx, (g) => ({
      ...g,
      questions: [...g.questions, newQ],
    }));
  }

  async function handleImageUpload(
    file: File,
    onAddMedia: (item: MediaItem) => void,
    entityId: string
  ) {
    setUploadingId(entityId);
    try {
      const res = await uploadAsset(file);
      onAddMedia({ type: "image", asset_id: res.asset_id, alt: file.name || "题图" });
    } catch (err) {
      alert(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploadingId(null);
    }
  }

  async function handleRenderDiagram(
    q: Question,
    sIdx: number,
    gIdx: number,
    qIdx: number
  ) {
    setDiagramError(null);
    try {
      const spec = JSON.parse(diagramSpecText);
      const res = await renderDiagram({
        spec,
        alt: "声明式题图",
        stem: q.stem,
        answers: q.answers,
        sanitize: true,
      });
      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
        ...cur,
        media: [...cur.media, { type: "image", asset_id: res.asset_id, alt: res.alt }],
      }));
      setDiagramTargetQid(null);
    } catch (err) {
      setDiagramError(err instanceof Error ? err.message : "绘图失败");
    }
  }

  function assignUnparsed(
    uIdx: number,
    target: "ignore" | "stem" | "passage" | "answer"
  ) {
    const blk = doc.unparsed_blocks[uIdx];
    const nextUnparsed = doc.unparsed_blocks.filter((_, i) => i !== uIdx);
    if (target === "ignore" || doc.sections.length === 0) {
      onChange({ ...doc, unparsed_blocks: nextUnparsed });
      return;
    }
    const lastS = doc.sections.length - 1;
    const lastG = doc.sections[lastS].groups.length - 1;
    if (lastG < 0) {
      onChange({ ...doc, unparsed_blocks: nextUnparsed });
      return;
    }
    const lastQ = doc.sections[lastS].groups[lastG].questions.length - 1;
    const nextSections = doc.sections.map((s, si) => {
      if (si !== lastS) return s;
      return {
        ...s,
        groups: s.groups.map((g, gi) => {
          if (gi !== lastG) return g;
          if (target === "passage") {
            return {
              ...g,
              passage_body: g.passage_body ? `${g.passage_body}\n${blk.raw}` : blk.raw,
            };
          }
          if (lastQ < 0) return g;
          return {
            ...g,
            questions: g.questions.map((q, qi) => {
              if (qi !== lastQ) return q;
              if (target === "stem") {
                return { ...q, stem: q.stem ? `${q.stem}\n${blk.raw}` : blk.raw };
              }
              return { ...q, answers: [...q.answers, blk.raw] };
            }),
          };
        }),
      };
    });
    onChange({ ...doc, sections: nextSections, unparsed_blocks: nextUnparsed });
  }

  let globalQNum = 0;

  return (
    <div>
      {/* 卷头可选字段 */}
      <div className="card">
        <div className="card-header">
          <span className="card-title">卷头信息</span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowSources((v) => !v)}
          >
            {showSources ? "收起原文" : `查阅原文 (${doc.sources.length})`}
          </button>
        </div>
        <div className="field-row" style={{ marginBottom: 0 }}>
          <label className="inline-field">
            <span>年级</span>
            <input
              className="input"
              style={{ width: 116 }}
              value={doc.meta.grade ?? ""}
              placeholder="如 九年级"
              onChange={(e) =>
                onChange({
                  ...doc,
                  meta: {
                    ...doc.meta,
                    grade: e.target.value || undefined,
                  },
                })
              }
            />
          </label>
          <label className="inline-field">
            <span>时长 (分钟)</span>
            <input
              className="input"
              type="number"
              min={1}
              style={{ width: 84 }}
              value={doc.meta.minutes ?? ""}
              placeholder="90"
              onChange={(e) => {
                const v = parseInt(e.target.value, 10);
                onChange({
                  ...doc,
                  meta: {
                    ...doc.meta,
                    minutes: Number.isFinite(v) && v >= 1 ? v : undefined,
                  },
                });
              }}
            />
          </label>
        </div>

        {showSources && (
          <div style={{ marginTop: 10 }}>
            {doc.sources.length === 0 ? (
              <div className="muted">暂无导入原文记录。</div>
            ) : (
              doc.sources.map((src) => (
                <pre key={src.id} className="raw-source-pre">
                  {src.raw_source}
                </pre>
              ))
            )}
          </div>
        )}
      </div>

      {/* 检查问题列表 */}
      {issues.length > 0 && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">检查问题 ({issues.length})</span>
            <span className="muted">点击问题可跳转定位</span>
          </div>
          <div className="issue-list">
            {issues.map((issue, idx) => (
              <button
                key={idx}
                type="button"
                className={`issue-item ${issue.level}`}
                onClick={() => jumpToEntity(issue)}
              >
                <strong>{issue.level === "error" ? "错误" : "提示"}：</strong>
                <span>{issue.message}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 未归位片段 */}
      {doc.unparsed_blocks.length > 0 && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">
              待归位片段 ({doc.unparsed_blocks.length})
            </span>
          </div>
          {doc.unparsed_blocks.map((blk, uIdx) => (
            <div key={uIdx} className="unparsed-card">
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                原因：{blk.reason}
              </div>
              <pre style={{ margin: "0 0 8px 0", whiteSpace: "pre-wrap" }}>
                {blk.raw}
              </pre>
              <div className="field-row" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => assignUnparsed(uIdx, "stem")}
                >
                  归入题干
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => assignUnparsed(uIdx, "passage")}
                >
                  归入共享材料
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => assignUnparsed(uIdx, "answer")}
                >
                  归入答案
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  onClick={() => assignUnparsed(uIdx, "ignore")}
                >
                  忽略
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 大题与逐题编辑 */}
      {doc.sections.map((sec, sIdx) => {
        const hasKnownType = SECTION_TYPE_OPTIONS.some((o) => o.value === sec.section_type);
        return (
          <div
            key={sec.id}
            id={`entity-${sec.id}`}
            className="section-block"
          >
            <div className="field-row">
              <input
                className="input"
                style={{ flex: "1 1 160px", fontWeight: 600 }}
                value={sec.title}
                placeholder="大题标题"
                onChange={(e) =>
                  updateSection(sIdx, (s) => ({ ...s, title: e.target.value }))
                }
              />
              <select
                className="select"
                aria-label="大题题型"
                value={sec.section_type}
                onChange={(e) =>
                  updateSection(sIdx, (s) => ({ ...s, section_type: e.target.value }))
                }
              >
                {!hasKnownType && (
                  <option value={sec.section_type}>{sec.section_type} (自定义)</option>
                )}
                {SECTION_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <input
                className="input"
                type="number"
                min={0}
                style={{ width: 84 }}
                value={sec.score_each ?? ""}
                placeholder="每题分"
                onChange={(e) => {
                  const v = parseFloat(e.target.value);
                  updateSection(sIdx, (s) => ({
                    ...s,
                    score_each: Number.isFinite(v) && v >= 0 ? v : undefined,
                  }));
                }}
              />
              <button
                type="button"
                className="btn btn-sm btn-ghost-danger"
                onClick={() =>
                  onChange({
                    ...doc,
                    sections: doc.sections.filter((_, i) => i !== sIdx),
                  })
                }
              >
                删大题
              </button>
            </div>
            <input
              className="input"
              style={{ width: "100%", marginBottom: 8 }}
              value={sec.student_direction}
              placeholder="答题说明（可选，例如：每小题4分，请写出必要步骤）"
              onChange={(e) =>
                updateSection(sIdx, (s) => ({
                  ...s,
                  student_direction: e.target.value,
                }))
              }
            />

            {sec.groups.map((grp, gIdx) => {
              const showExtras =
                expandedGroupExtras[grp.id] ||
                sec.section_type === "word_bank" ||
                sec.section_type === "task_reading" ||
                (grp.word_bank && grp.word_bank.length > 0) ||
                (grp.task_options && grp.task_options.length > 0);

              return (
                <div key={grp.id} id={`entity-${grp.id}`} className="group-block">
                  <div className="field-row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                    <label className="field-label" style={{ marginBottom: 0 }}>
                      共享材料 / 阅读短文 {sec.groups.length > 1 ? `（题组 ${gIdx + 1}）` : ""}
                    </label>
                    <div className="topbar-group">
                      {!showExtras && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            setExpandedGroupExtras((prev) => ({ ...prev, [grp.id]: true }))
                          }
                        >
                          + 词库/任务项
                        </button>
                      )}
                      <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                        {uploadingId === grp.id ? "上传中..." : "+ 材料图"}
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          style={{ display: "none" }}
                          onChange={(e) => {
                            const file = e.target.files?.[0];
                            if (file) {
                              handleImageUpload(
                                file,
                                (item) =>
                                  updateGroup(sIdx, gIdx, (g) => ({
                                    ...g,
                                    media: [...g.media, item],
                                  })),
                                grp.id
                              );
                            }
                            e.target.value = "";
                          }}
                        />
                      </label>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() =>
                          updateGroup(sIdx, gIdx, (g) => ({
                            ...g,
                            media: [
                              ...g.media,
                              {
                                type: "table",
                                rows: [
                                  ["项目", "数值 1", "数值 2"],
                                  ["示例", "", ""],
                                ],
                              },
                            ],
                          }))
                        }
                      >
                        + 材料表
                      </button>
                      {sec.groups.length > 1 && (
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost-danger"
                          onClick={() =>
                            updateSection(sIdx, (s) => ({
                              ...s,
                              groups: s.groups.filter((_, j) => j !== gIdx),
                            }))
                          }
                        >
                          删题组
                        </button>
                      )}
                    </div>
                  </div>

                  <textarea
                    className="textarea"
                    rows={2}
                    value={grp.passage_body}
                    placeholder="共享材料 / 阅读短文（可选，无则留空）"
                    onChange={(e) =>
                      updateGroup(sIdx, gIdx, (g) => ({
                        ...g,
                        passage_body: e.target.value,
                      }))
                    }
                  />

                  {showExtras && (
                    <div className="group-extras">
                      <div style={{ marginBottom: 6 }}>
                        <label className="field-label">选词词库（逗号或空格分隔）</label>
                        <input
                          className="input"
                          style={{ width: "100%" }}
                          value={(grp.word_bank ?? []).join(", ")}
                          placeholder="如：happy, carefully, explore, discover"
                          onChange={(e) => {
                            const words = e.target.value
                              .split(/[,，\n]+/)
                              .map((w) => w.trim())
                              .filter(Boolean);
                            updateGroup(sIdx, gIdx, (g) => ({
                              ...g,
                              word_bank: words.length > 0 ? words : undefined,
                            }));
                          }}
                        />
                      </div>
                      <div>
                        <label className="field-label">任务选项（每行一项，用于任务型阅读）</label>
                        <textarea
                          className="textarea"
                          rows={2}
                          value={(grp.task_options ?? []).join("\n")}
                          placeholder="A. 选项说明..."
                          onChange={(e) => {
                            const opts = e.target.value
                              .split("\n")
                              .map((line) => line.trim())
                              .filter(Boolean);
                            updateGroup(sIdx, gIdx, (g) => ({
                              ...g,
                              task_options: opts.length > 0 ? opts : undefined,
                            }));
                          }}
                        />
                      </div>
                    </div>
                  )}

                  <MediaEditorList
                    media={grp.media}
                    onUpdate={(nextMedia) =>
                      updateGroup(sIdx, gIdx, (g) => ({ ...g, media: nextMedia }))
                    }
                  />

                  {grp.questions.map((q, qIdx) => {
                    globalQNum += 1;
                    const displayNum = globalQNum;
                    return (
                      <div
                        key={q.id}
                        id={`entity-${q.id}`}
                        className={`question-block ${highlightedId === q.id ? "highlighted" : ""}`}
                      >
                        <div className="field-row" style={{ justifyContent: "space-between" }}>
                          <span className="q-num-pill">第 {displayNum} 题</span>
                          <div className="topbar-group">
                            <input
                              className="input"
                              type="number"
                              min={0}
                              style={{ width: 72 }}
                              value={q.points_value ?? ""}
                              placeholder="分值"
                              onChange={(e) => {
                                const v = parseFloat(e.target.value);
                                updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                  ...cur,
                                  points_value: Number.isFinite(v) && v >= 0 ? v : undefined,
                                }));
                              }}
                            />
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={qIdx === 0}
                              onClick={() => moveQuestion(sIdx, gIdx, qIdx, -1)}
                            >
                              上移
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={qIdx === grp.questions.length - 1}
                              onClick={() => moveQuestion(sIdx, gIdx, qIdx, 1)}
                            >
                              下移
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-ghost-danger"
                              onClick={() =>
                                updateGroup(sIdx, gIdx, (g) => ({
                                  ...g,
                                  questions: g.questions.filter((_, k) => k !== qIdx),
                                }))
                              }
                            >
                              删除
                            </button>
                          </div>
                        </div>

                        <label className="field-label">题干（支持 $...$ 行内公式与 $$...$$ 独立公式）</label>
                        <textarea
                          className="textarea"
                          rows={2}
                          value={q.stem}
                          onChange={(e) =>
                            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                              ...cur,
                              stem: e.target.value,
                            }))
                          }
                        />

                        {/* 选项 A-H */}
                        {q.options.length > 0 && (
                          <div style={{ marginTop: 8 }}>
                            <label className="field-label">选项</label>
                            {q.options.map((opt, oIdx) => (
                              <div key={opt.key} className="option-row">
                                <strong style={{ width: 20 }}>{opt.key}.</strong>
                                <input
                                  className="input"
                                  style={{ flex: 1 }}
                                  value={opt.text}
                                  onChange={(e) =>
                                    updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                      ...cur,
                                      options: cur.options.map((o, oi) =>
                                        oi === oIdx ? { ...o, text: e.target.value } : o
                                      ),
                                    }))
                                  }
                                />
                                <button
                                  type="button"
                                  className="btn btn-sm btn-ghost-danger"
                                  onClick={() =>
                                    updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                      ...cur,
                                      options: cur.options.filter((_, oi) => oi !== oIdx),
                                    }))
                                  }
                                >
                                  删
                                </button>
                              </div>
                            ))}
                          </div>
                        )}

                        {/* 小题 subparts */}
                        {q.subparts.length > 0 && (
                          <div className="subparts-box">
                            <label className="field-label">小题（(1) (2)）</label>
                            {q.subparts.map((sp: QuestionPart, spIdx: number) => (
                              <div key={sp.id} className="subpart-row">
                                <div className="field-row" style={{ marginBottom: 4 }}>
                                  <strong style={{ fontSize: 12 }}>({spIdx + 1})</strong>
                                  <input
                                    className="input"
                                    style={{ flex: 1, minWidth: 140 }}
                                    value={sp.stem}
                                    placeholder="小题题干"
                                    onChange={(e) =>
                                      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                        ...cur,
                                        subparts: cur.subparts.map((item, idx) =>
                                          idx === spIdx ? { ...item, stem: e.target.value } : item
                                        ),
                                      }))
                                    }
                                  />
                                  <input
                                    className="input"
                                    type="number"
                                    min={0}
                                    style={{ width: 64 }}
                                    value={sp.points_value ?? ""}
                                    placeholder="分"
                                    onChange={(e) => {
                                      const v = parseFloat(e.target.value);
                                      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                        ...cur,
                                        subparts: cur.subparts.map((item, idx) =>
                                          idx === spIdx
                                            ? { ...item, points_value: Number.isFinite(v) && v >= 0 ? v : undefined }
                                            : item
                                        ),
                                      }));
                                    }}
                                  />
                                  <button
                                    type="button"
                                    className="btn btn-sm btn-ghost-danger"
                                    onClick={() =>
                                      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                        ...cur,
                                        subparts: cur.subparts.filter((_, idx) => idx !== spIdx),
                                      }))
                                    }
                                  >
                                    删
                                  </button>
                                </div>
                                <input
                                  className="input input-xs"
                                  style={{ width: "100%" }}
                                  value={sp.answers.join("；")}
                                  placeholder="小题答案（多空用分号分隔）"
                                  onChange={(e) => {
                                    const arr = e.target.value
                                      .split(/[；;]/)
                                      .map((s) => s.trim())
                                      .filter(Boolean);
                                    updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                      ...cur,
                                      subparts: cur.subparts.map((item, idx) =>
                                        idx === spIdx ? { ...item, answers: arr } : item
                                      ),
                                    }));
                                  }}
                                />
                              </div>
                            ))}
                          </div>
                        )}

                        <div className="field-row" style={{ marginTop: 6, marginBottom: 4 }}>
                          {q.options.length < 8 && (
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => {
                                const used = new Set(q.options.map((o) => o.key));
                                const nextKey = OPTION_KEYS.find((k) => !used.has(k));
                                if (!nextKey) return;
                                updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                  ...cur,
                                  options: [...cur.options, { key: nextKey, text: "" }],
                                }));
                              }}
                            >
                              + 添加选项
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                ...cur,
                                subparts: [
                                  ...cur.subparts,
                                  { id: uid("sp"), stem: "", answers: [], media: [] },
                                ],
                              }))
                            }
                          >
                            + 添加小题
                          </button>
                        </div>

                        <div className="field-row" style={{ marginTop: 8 }}>
                          <div style={{ flex: "1 1 160px" }}>
                            <label className="field-label">答案（多空用分号；分隔）</label>
                            <input
                              className="input"
                              style={{ width: "100%" }}
                              value={q.answers.join("；")}
                              placeholder="如 A 或 x = 2"
                              onChange={(e) => {
                                const raw = e.target.value;
                                const arr = raw
                                  .split(/[；;]/)
                                  .map((s) => s.trim())
                                  .filter(Boolean);
                                updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                  ...cur,
                                  answers: arr,
                                }));
                              }}
                            />
                          </div>
                          <div style={{ width: 90 }}>
                            <label className="field-label">留白行数</label>
                            <input
                              className="input"
                              type="number"
                              min={0}
                              style={{ width: "100%" }}
                              value={q.answer_lines ?? ""}
                              onChange={(e) => {
                                const v = parseInt(e.target.value, 10);
                                updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                  ...cur,
                                  answer_lines: Number.isFinite(v) && v >= 0 ? v : undefined,
                                }));
                              }}
                            />
                          </div>
                        </div>

                        <label className="field-label">解析</label>
                        <textarea
                          className="textarea"
                          rows={1}
                          value={q.explanation}
                          placeholder="教师版解析（学生卷中自动隐藏）"
                          onChange={(e) =>
                            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                              ...cur,
                              explanation: e.target.value,
                            }))
                          }
                        />

                        {/* 题图上传 / 声明式绘图 / 表格 */}
                        <div className="field-row" style={{ marginTop: 8, marginBottom: 0 }}>
                          <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                            {uploadingId === q.id ? "上传中..." : "上传题图"}
                            <input
                              type="file"
                              accept="image/png,image/jpeg,image/webp"
                              style={{ display: "none" }}
                              onChange={(e) => {
                                const file = e.target.files?.[0];
                                if (file) {
                                  handleImageUpload(
                                    file,
                                    (item) =>
                                      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                        ...cur,
                                        media: [...cur.media, item],
                                      })),
                                    q.id
                                  );
                                }
                                e.target.value = "";
                              }}
                            />
                          </label>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              setDiagramTargetQid(diagramTargetQid === q.id ? null : q.id)
                            }
                          >
                            声明式绘图
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                                ...cur,
                                media: [
                                  ...cur.media,
                                  {
                                    type: "table",
                                    rows: [
                                      ["列 1", "列 2", "列 3"],
                                      ["", "", ""],
                                    ],
                                  },
                                ],
                              }))
                            }
                          >
                            + 插入表格
                          </button>
                        </div>

                        <MediaEditorList
                          media={q.media}
                          onUpdate={(nextMedia) =>
                            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                              ...cur,
                              media: nextMedia,
                            }))
                          }
                        />

                        {diagramTargetQid === q.id && (
                          <div className="diagram-panel">
                            <div className="field-row" style={{ marginBottom: 6 }}>
                              <span className="muted">快速模板：</span>
                              {DIAGRAM_PRESETS.map((preset) => (
                                <button
                                  key={preset.id}
                                  type="button"
                                  className="btn btn-sm"
                                  onClick={() => {
                                    setDiagramSpecText(preset.spec);
                                    setDiagramError(null);
                                  }}
                                >
                                  {preset.label}
                                </button>
                              ))}
                            </div>
                            <textarea
                              className="textarea mono-textarea"
                              rows={4}
                              value={diagramSpecText}
                              onChange={(e) => setDiagramSpecText(e.target.value)}
                            />
                            {diagramError && (
                              <div className="issue-item error" style={{ marginTop: 4 }}>
                                {diagramError}
                              </div>
                            )}
                            <div className="field-row" style={{ marginTop: 6, marginBottom: 0 }}>
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                onClick={() => handleRenderDiagram(q, sIdx, gIdx, qIdx)}
                              >
                                生成并插入题图
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => setDiagramTargetQid(null)}
                              >
                                取消
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}

                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ marginTop: 8 }}
                    onClick={() => addQuestion(sIdx, gIdx, sec.section_type)}
                  >
                    + 新增题目
                  </button>
                </div>
              );
            })}

            <div className="field-row" style={{ marginTop: 10, marginBottom: 0 }}>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => addGroup(sIdx)}
              >
                + 新增题组（新共享材料）
              </button>
            </div>
          </div>
        );
      })}

      <button type="button" className="btn btn-add-section" onClick={addSection}>
        + 新增大题
      </button>
    </div>
  );
}
