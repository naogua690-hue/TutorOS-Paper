import { useState } from "react";
import type {
  CheckIssue,
  MediaItem,
  OptionKey,
  PaperDocument,
  PaperSection,
  Question,
  QuestionGroup,
} from "../../../contracts/types";
import { renderDiagram, uploadAsset } from "../api";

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

export function Editor({
  doc,
  issues,
  highlightedId,
  onHighlight,
  onChange,
}: EditorProps) {
  const [showSources, setShowSources] = useState(false);
  const [diagramTargetQid, setDiagramTargetQid] = useState<string | null>(null);
  const [diagramSpecText, setDiagramSpecText] = useState(
    '{"kind":"number_line","min":-3,"max":5,"points":[{"x":2,"label":"A"}]}'
  );
  const [diagramError, setDiagramError] = useState<string | null>(null);
  const [uploadingId, setUploadingId] = useState<string | null>(null);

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

  function addQuestion(sIdx: number, gIdx: number) {
    const newQ: Question = {
      id: uid("q"),
      qtype: "short_answer",
      stem: "",
      options: [],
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
          <label style={{ fontSize: 12 }}>
            年级：
            <input
              className="input"
              style={{ width: 110, marginLeft: 4 }}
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
          <label style={{ fontSize: 12 }}>
            时长(分钟)：
            <input
              className="input"
              type="number"
              min={1}
              style={{ width: 80, marginLeft: 4 }}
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
                <pre
                  key={src.id}
                  style={{
                    background: "var(--surface-muted)",
                    padding: 8,
                    borderRadius: 6,
                    fontSize: 12,
                    maxHeight: 160,
                    overflow: "auto",
                    whiteSpace: "pre-wrap",
                  }}
                >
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
            <div
              key={uIdx}
              style={{
                padding: 8,
                background: "var(--warning-bg)",
                borderRadius: 6,
                marginBottom: 8,
                fontSize: 12,
              }}
            >
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                原因：{blk.reason}
              </div>
              <pre style={{ margin: "0 0 6px 0", whiteSpace: "pre-wrap" }}>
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
                  className="btn btn-sm"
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
      {doc.sections.map((sec, sIdx) => (
        <div
          key={sec.id}
          id={`entity-${sec.id}`}
          className="section-block"
        >
          <div className="field-row">
            <input
              className="input"
              style={{ flex: 1, fontWeight: 600 }}
              value={sec.title}
              placeholder="大题标题"
              onChange={(e) =>
                updateSection(sIdx, (s) => ({ ...s, title: e.target.value }))
              }
            />
            <input
              className="input"
              style={{ width: 110 }}
              value={sec.section_type}
              placeholder="题型"
              onChange={(e) =>
                updateSection(sIdx, (s) => ({ ...s, section_type: e.target.value }))
              }
            />
            <input
              className="input"
              type="number"
              min={0}
              style={{ width: 85 }}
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
              className="btn btn-sm"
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
            placeholder="答题说明（可选）"
            onChange={(e) =>
              updateSection(sIdx, (s) => ({
                ...s,
                student_direction: e.target.value,
              }))
            }
          />

          {sec.groups.map((grp, gIdx) => (
            <div key={grp.id} id={`entity-${grp.id}`} className="group-block">
              <label className="field-label">共享材料 / 阅读短文</label>
              <textarea
                className="textarea"
                rows={2}
                value={grp.passage_body}
                placeholder="共享材料（可选）"
                onChange={(e) =>
                  updateGroup(sIdx, gIdx, (g) => ({
                    ...g,
                    passage_body: e.target.value,
                  }))
                }
              />

              {grp.questions.map((q, qIdx) => (
                <div
                  key={q.id}
                  id={`entity-${q.id}`}
                  className={`question-block ${highlightedId === q.id ? "highlighted" : ""}`}
                >
                  <div className="field-row" style={{ justifyContent: "space-between" }}>
                    <strong>第 {qIdx + 1} 题</strong>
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
                        className="btn btn-sm"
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

                  <label className="field-label">题干（支持 $...$ 公式）</label>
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
                            className="btn btn-sm"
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

                  {q.options.length < 8 && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ marginTop: 4 }}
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

                  <div className="field-row" style={{ marginTop: 8 }}>
                    <div style={{ flex: 1, minWidth: 160 }}>
                      <label className="field-label">答案（多空用分号；分隔）</label>
                      <input
                        className="input"
                        style={{ width: "100%" }}
                        value={q.answers.join("；")}
                        placeholder="如 A 或 2"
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
                    onChange={(e) =>
                      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
                        ...cur,
                        explanation: e.target.value,
                      }))
                    }
                  />

                  {/* 题图上传 / 声明式绘图 */}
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
                    {q.media.length > 0 && (
                      <span className="muted">已附 {q.media.length} 项媒体</span>
                    )}
                  </div>

                  {diagramTargetQid === q.id && (
                    <div style={{ marginTop: 8, padding: 8, background: "var(--surface-muted)", borderRadius: 6 }}>
                      <textarea
                        className="textarea"
                        rows={2}
                        style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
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
                      </div>
                    </div>
                  )}
                </div>
              ))}

              <button
                type="button"
                className="btn btn-sm"
                style={{ marginTop: 8 }}
                onClick={() => addQuestion(sIdx, gIdx)}
              >
                + 新增题目
              </button>
            </div>
          ))}
        </div>
      ))}

      <button type="button" className="btn" onClick={addSection}>
        + 新增大题
      </button>
    </div>
  );
}
