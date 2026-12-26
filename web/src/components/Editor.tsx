import { mediaLabel, withCaption } from "../../../packages/paper-core/src/filter";
import { importHint, removeBlockIssue } from "../../../packages/paper-core/src/importHints";
import { useEffect, useRef, useState } from "react";
import * as edit from "../../../packages/paper-core/src/document";
import { computeNumbering, resolveQuestionScore, resolvePassageBlanks } from "../../../packages/paper-core/src/numbering";
import { MathText } from "./MathText";
import { renderMedia } from "./Preview";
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
import { saveLocalAsset } from "../localStore";
import { AssetImage } from "./AssetImage";
import { DIAGRAM_PRESETS, SECTION_TYPE_OPTIONS } from "../constants";
import {
  isBinaryTfOptions,
  isTrueFalseQuestion,
  normalizeTrueFalseStem,
} from "../../../packages/paper-core/src/constants";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D", "E", "F", "G", "H"];

function inferImageExt(file: File): "png" | "jpg" | "webp" {
  const mime = (file.type || "").toLowerCase();
  if (mime === "image/jpeg" || mime === "image/jpg") return "jpg";
  if (mime === "image/webp") return "webp";
  if (mime === "image/png") return "png";
  const lowerName = (file.name || "").toLowerCase();
  if (lowerName.endsWith(".jpg") || lowerName.endsWith(".jpeg")) return "jpg";
  if (lowerName.endsWith(".webp")) return "webp";
  return "png";
}

async function computeSha256Hex(bytes: Uint8Array): Promise<string> {
  const copy = new Uint8Array(bytes);
  const digest = await crypto.subtle.digest("SHA-256", copy);
  const hashBytes = new Uint8Array(digest);
  let hex = "";
  for (let i = 0; i < hashBytes.length; i++) {
    hex += hashBytes[i].toString(16).padStart(2, "0");
  }
  return hex;
}

interface EditorProps {
  doc: PaperDocument;
  issues: CheckIssue[];
  highlightedId: string | null;
  onHighlight: (id: string) => void;
  onDelete: (doc: PaperDocument, number: number) => void;
  numbering: ReturnType<typeof computeNumbering>;
  onChange: (next: PaperDocument, checks?: CheckIssue[]) => void;
  onVariant?:(source:string)=>void;
  showKeys?:boolean;
  offlineMode?: boolean;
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
              <AssetImage
                assetId={m.asset_id}
                alt={m.alt || "题图"}
                className="media-thumb"
              />
              <div className="media-chip-meta">
                {mediaLabel(m.alt).prefix}
                <input
                  className="input input-xs"
                  value={mediaLabel(m.alt).caption}
                aria-label={mediaLabel(m.alt).prefix + "图片说明"}
                  placeholder="图片说明"
                  onChange={(e) => {
                    const next = media.map((item, idx) =>
                      idx === mIdx && item.type === "image"
                        ? { ...item, alt: withCaption(item.alt, e.target.value) }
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
  numbering,
  onDelete,
  onChange,
  onVariant,showKeys,
  offlineMode = false,
}: EditorProps) {
  const [showSources, setShowSources] = useState(false);
  const [diagramTargetQid, setDiagramTargetQid] = useState<string | null>(null);
  const [diagramSpecText, setDiagramSpecText] = useState(DIAGRAM_PRESETS[0].spec);
  const [diagramError, setDiagramError] = useState<string | null>(null);
  const [uploadingId, setUploadingId] = useState<string | null>(null);
  const [expandedGroupExtras, setExpandedGroupExtras] = useState<Record<string, boolean>>({});


  const [active, setActive] = useState<string | null>(null);
  const pointerDown = useRef(false);
  const [material, setMaterial] = useState<string | null>(null);
  const [targets, setTargets] = useState<Record<number, string>>({});
  const latest = useRef({ doc, onChange });
  latest.current = { doc, onChange };
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (!active) return;
    if (!document.getElementById(`entity-${active}`)) {
      setActive(null);
      return;
    }
    function closeOutside(event: Event) {
      if (!event.composedPath().some(node => node instanceof HTMLElement && node.classList.contains("question-block"))) {
        setActive(current => current === active ? null : current);
      }
    }
    // Wait for click to avoid moving another question out from under the pointer.
    function startPointer() { pointerDown.current = true; }
    function endPointer() { pointerDown.current = false; }
    document.addEventListener("pointerdown", startPointer, true);
    document.addEventListener("pointerup", endPointer, true);
    document.addEventListener("pointercancel", endPointer, true);
    document.addEventListener("click", closeOutside, true);
    return () => {
      endPointer();
      document.removeEventListener("pointerdown", startPointer, true);
      document.removeEventListener("pointerup", endPointer, true);
      document.removeEventListener("pointercancel", endPointer, true);
      document.removeEventListener("click", closeOutside, true);
    };
  }, [active, doc.sections]);

  const destinations = doc.sections.flatMap((sec, i) => sec.groups.map((grp, j) => ({
    sec, grp, label: `${numbering.sections[i].displayHeading} · 题组 ${j + 1}`,
  })));

  function jumpToEntity(issue: CheckIssue) {
    if (issue.code === "unparsed_block") {
      const idx = issues.filter(item => item.code === "unparsed_block").indexOf(issue);
      onHighlight(`unparsed-${idx}`);
      return;
    }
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
  }

  function updateSection(i: number, change: (s: PaperSection) => PaperSection) {
    const sec = doc.sections[i];
    onChange(edit.updateSection(doc, sec.id, change(sec)));
  }

  // Uploads may complete after another edit or reorder. Resolve by stable ID.
  function updateGroup(i: number, j: number, change: (g: QuestionGroup) => QuestionGroup) {
    const sec = doc.sections[i];
    const id = sec.groups[j].id;
    const current = latest.current;
    const group = current.doc.sections.find(s => s.id === sec.id)?.groups.find(g => g.id === id);
    if (mounted.current && group) current.onChange(edit.updateGroup(current.doc, sec.id, id, change(group)));
  }

  function updateQuestion(i: number, j: number, k: number, change: (q: Question) => Question) {
    const sec = doc.sections[i];
    const grp = sec.groups[j];
    const id = grp.questions[k].id;
    const current = latest.current;
    const question = current.doc.sections.find(s => s.id === sec.id)?.groups
      .find(g => g.id === grp.id)?.questions.find(q => q.id === id);
    if (mounted.current && question) current.onChange(edit.updateQuestion(current.doc, sec.id, grp.id, id, change(question)));
  }

  async function handleImageUpload(
    file: File,
    onAddMedia: (item: MediaItem) => void,
    entityId: string
  ) {
    setUploadingId(entityId);
    try {
      if (file.size > 20 * 1024 * 1024) throw new Error("图片超过 20 MB");
      const ext = inferImageExt(file);
      const bytes = new Uint8Array(await file.arrayBuffer());
      const assetId = await computeSha256Hex(bytes);
      if (offlineMode) {
        await saveLocalAsset(assetId, bytes, ext);
        onAddMedia({ type: "image", asset_id: assetId, alt: file.name || "题图" });
        return;
      }
      const res = await uploadAsset(file);
      // Best-effort cache locally so offline preview/export also works
      void saveLocalAsset(res.asset_id, bytes, ext).catch(() => {});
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
    if (offlineMode) {
      setDiagramError("离线模式暂不支持绘制题图，请使用「上传题图」。");
      return;
    }
    setDiagramError(null);
    try {
      const spec = JSON.parse(diagramSpecText);
      const res = await renderDiagram({
        spec,
        alt: "题图",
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
      setDiagramError(err instanceof SyntaxError ? "绘图内容有误，请重新选择示例并检查填写的数字。" : err instanceof Error ? err.message : "绘图失败");
    }
  }

  return (
    <div>
      {/* 卷头可选字段 */}
      <div className="document-head" id={`entity-${doc.meta.id}`}>
        <h1><input aria-label="试卷标题" value={doc.meta.title} placeholder="未命名试卷" onChange={e=>onChange(edit.updateMeta(doc,{title:e.target.value}))}/></h1>
        <div className="field-row">
          <label className="inline-field">
            <span>年级</span>
            <input
              className="input"
              style={{ width: 116 }}
              value={doc.meta.grade ?? ""}
              placeholder="如 九年级"
              onChange={e => onChange(edit.updateMeta(doc, { grade: e.target.value || undefined }))}
            />
          </label>
          <label className="inline-field">
            <span>时长 (分钟)</span>
            <input
              className="input"
              type="number"
              min={1}
              style={{ width: 96 }}
              value={doc.meta.minutes ?? ""}
              placeholder="未设时长"
              onChange={(e) => {
                const v = parseInt(e.target.value, 10);
                onChange(edit.updateMeta(doc, { minutes: v >= 1 ? v : undefined }));
              }}
            />
          </label>
          <button
            type="button"
            className="btn btn-sm"
            hidden={!doc.sources.length}
            onClick={() => setShowSources((v) => !v)}
          >
            {showSources ? "收起原文" : "查看原文"}
          </button>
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

        {doc.unparsed_blocks.map((blk, uIdx) => {
          const hint = importHint(doc, uIdx);
          const target = destinations.find(t => t.grp.id === targets[uIdx]) ?? destinations[0];
          const last = target?.grp.questions[target.grp.questions.length - 1];
          function commitBlock(next: PaperDocument) {
            onChange(next, removeBlockIssue(issues, uIdx, doc, next));
            setTargets({});
          }
          function assign(kind: "new" | "stem" | "passage" | "answer") {
            if (!target) return;
            const { sec, grp } = target;
            const rest = edit.dismissUnparsedBlock(doc, uIdx);
            if (kind === "new") commitBlock(edit.assignUnparsedBlockToGroup(doc, uIdx, sec.id, grp.id));
            else if (kind === "passage") commitBlock(edit.updateGroup(rest, sec.id, grp.id, {
              passage_body: [grp.passage_body, blk.raw].filter(Boolean).join("\n"),
            }));
            else if (last) commitBlock(edit.updateQuestion(rest, sec.id, grp.id, last.id, kind === "stem"
              ? { stem: [last.stem, blk.raw].filter(Boolean).join("\n") }
              : { answers: [...last.answers, blk.raw] }));
            onHighlight(grp.id);
          }
          return <div key={uIdx} id={`entity-unparsed-${uIdx}`}
            className={`unparsed-card ${highlightedId === `unparsed-${uIdx}` ? "highlighted" : ""}`}>
            <div>{blk.reason}</div>
            <pre className="raw-source-pre">{blk.raw}</pre>
            {hint && <button className="btn btn-sm btn-primary" onClick={() => {
              if (hint.kind === "title" && doc.meta.title !== "未命名试卷" && !confirm("替换当前卷名？")) return;
              commitBlock(hint.apply());
            }}>{hint.label}</button>}
            <div className="field-row">
              <select className="select" aria-label="目标大题与题组" value={target?.grp.id ?? ""}
                onChange={e => setTargets({ ...targets, [uIdx]: e.target.value })}>
                {!target && <option value="">请先添加大题</option>}
                {destinations.map(t => <option key={t.grp.id} value={t.grp.id}>{t.label}</option>)}
              </select>
              <button className="btn btn-sm" disabled={!target} onClick={() => assign("new")}>归为新题</button>
              <button className="btn btn-sm" disabled={!target} onClick={() => assign("passage")}>归入共享材料</button>
              <button className="btn btn-sm" disabled={!last} title="追加到组内末题" onClick={() => assign("stem")}>归入题干</button>
              <button className="btn btn-sm" disabled={!last} title="追加到组内末题" onClick={() => assign("answer")}>归入答案</button>
              <button className="btn btn-sm" onClick={() => commitBlock(edit.dismissUnparsedBlock(doc, uIdx))}>忽略</button>
            </div>
          </div>;
        })}
        </div>
      )}

      {!doc.sections.length && <div className="start-paper">
        <h2>从第一道大题开始</h2>
        <p></p>
      </div>}
      {/* 大题与逐题编辑 */}
      {doc.sections.map((sec, sIdx) => {
        const hasKnownType = SECTION_TYPE_OPTIONS.some((o) => o.value === sec.section_type);
        return (
          <div
            key={sec.id}
            id={`entity-${sec.id}`}
            className={`section-block ${highlightedId === sec.id ? "highlighted" : ""}`}
          >
            <div className="field-row section-title">
              {!/^[一二三四五六七八九十百]+[、.．]/.test(sec.title.trim()) &&
                <strong>{numbering.sections[sIdx].displayNumeral}、</strong>}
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
                    {opt.label.split(' (')[0]}
                  </option>
                ))}
              </select>
              <input
                className="input"
                type="number"
                min={0}
                style={{ width: 84 }}
                aria-label="每题分值"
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
                onClick={() => {if(confirm("删除整道大题和其中的所有小题？"))onChange(edit.deleteSection(doc, sec.id))}}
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
                <div key={grp.id} id={`entity-${grp.id}`} className={`group-block ${highlightedId === grp.id ? "highlighted" : ""}`}>
                  {sec.groups.length > 1 && <>
                    {([-1, 1] as const).map(delta =>
                      <button key={delta} className="btn btn-sm" disabled={!sec.groups[gIdx + delta]}
                        onClick={() => { onChange(edit.moveGroup(doc, sec.id, grp.id, delta)); onHighlight(grp.id); }}>
                        {delta < 0 ? "整组上移" : "整组下移"}
                      </button>)}
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost-danger"
                      onClick={() => {if(confirm("删除这组材料及关联小题？"))onChange(edit.deleteGroup(doc, sec.id, grp.id))}}
                    >
                      删题组
                    </button>
                  </>}
                  {(edit.hasMaterial(grp) || showExtras || material === grp.id || /reading|cloze/.test(sec.section_type) || !grp.questions.length) &&
                  <button className="material-toggle" aria-expanded={material === grp.id}
                    onClick={() => setMaterial(material === grp.id ? null : grp.id)}>
                    {material === grp.id ? "收起材料" : grp.passage_body || grp.media.length || showExtras ? "编辑共享材料" : "+ 共享材料"}
                    {sec.groups.length > 1 && ` · 题组 ${gIdx + 1}`}
                  </button>}
                  {material !== grp.id ? <div className="passage">
                    <MathText text={resolvePassageBlanks(grp.passage_body, sec.section_type,
                      numbering.questionNoById[grp.questions[0]?.id] ?? 1, grp.questions.length)} />
                    {grp.word_bank?.length ? <div>{grp.word_bank.join(" · ")}</div> : null}
                    {grp.task_options?.map((option, idx) => <div key={idx}><MathText text={option} /></div>)}
                    {renderMedia(grp.media)}
                  </div> : <>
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
                        <label className="field-label">选词词库（逗号分隔）</label>
                        <input
                          className="input"
                          style={{ width: "100%" }}
                          value={(grp.word_bank ?? []).join(",")}
                          placeholder="如：happy, carefully, explore, discover"
                          onChange={(e) => {
                            const words = e.target.value
                              .split(/[,，\n]+/);
                            updateGroup(sIdx, gIdx, (g) => ({
                              ...g,
                              word_bank: e.target.value.trim() ? words : undefined,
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
                              .split("\n");
                            updateGroup(sIdx, gIdx, (g) => ({
                              ...g,
                              task_options: e.target.value.trim() ? opts : undefined,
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

                  </>}
                  {grp.questions.map((q, qIdx) => {
                    const displayNum = numbering.questionNoById[q.id];
                    const move = (delta: -1 | 1) => {
                      onChange(edit.moveQuestion(doc, sec.id, grp.id, q.id, delta));
                      onHighlight(q.id);
                    };
                    const mark = highlightedId === q.id ? "highlighted" : "";
                    const variantButton = onVariant && <button className="btn btn-sm" onClick={()=>onVariant([
                      grp.passage_body,grp.word_bank?.join(" "),q.stem,
                      ...q.options.map(o=>o.key+". "+o.text),
                      ...q.subparts.map(part=>part.stem)
                    ].filter(Boolean).join("\n"))}>出类似题</button>;
                    const questionActions = <>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={!edit.adjacentQuestion(sec, gIdx, qIdx, -1)}
                        onClick={() => move(-1)}
                      >
                        上移
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={!edit.adjacentQuestion(sec, gIdx, qIdx, 1)}
                        onClick={() => move(1)}
                      >
                        下移
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost-danger"
                        onClick={() => onDelete(edit.deleteQuestion(doc, sec.id, grp.id, q.id), displayNum)}
                      >
                        删除
                      </button>
                    </>;
                    if (active !== q.id) {
                      const open = () => {
                        setActive(q.id);
                        onHighlight(q.id);
                      };
                      const isTf = isTrueFalseQuestion(q, sec.section_type);
                      const readStem = isTf ? normalizeTrueFalseStem(q.stem) : (q.stem || "点击编辑题干");
                      const readOptions = isTf && isBinaryTfOptions(q.options) ? [] : q.options;
                      return <div key={q.id} id={`entity-${q.id}`} className="readCard">
                        <div role="button" tabIndex={0}
                          aria-label={`编辑第 ${displayNum} 题`} className={`question-read ${mark}`}
                          onClick={open} onKeyDown={e => {
                            if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
                          }}>
                          <strong>{displayNum}.</strong>
                          <div>
                            <MathText text={readStem} />
                            {renderMedia(q.media)}
                            <div className="read-options">
                              {readOptions.map(o => <div key={o.key}>{o.key}. <MathText text={o.text} /></div>)}
                            </div>
                            {q.subparts.map((part, n) => <div key={part.id}>（{n + 1}）<MathText text={part.stem} />
                              {part.points_value != null && `（${part.points_value} 分）`}{renderMedia(part.media)}</div>)}
                          </div>
                          <span className="muted">{resolveQuestionScore(q, sec)} 分</span>
                          {showKeys&&<div className="teacherKey">
                            <strong>答案　</strong><MathText text={q.answers.join("；")||"待补充"}/>
                            {q.subparts.map((part,i)=><div key={part.id}>（{i+1}）<MathText text={part.answers.join("；")}/></div>)}
                            {q.explanation&&<div><MathText text={q.explanation}/></div>}
                          </div>}
                        </div>
                        <div className="questionActions" role="group" aria-label={"第 " + displayNum + " 题操作"}>
                          <button className="btn btn-sm" onClick={open}>编辑</button>
                          {questionActions}
                          {variantButton}
                        </div>
                      </div>;
                    }
                    return (
                      <div
                        key={q.id}
                        id={`entity-${q.id}`}
                        className={`question-block ${highlightedId === q.id ? "highlighted" : ""}`}
                        onKeyDown={e => { if (e.key === "Escape" && !e.nativeEvent.isComposing) setActive(null); }}
                        onBlur={e => {
                          if (!pointerDown.current && !e.currentTarget.contains(e.relatedTarget)) setActive(null);
                        }}
                      >
                        <div className="field-row" style={{ justifyContent: "space-between" }}>
                          <span className="q-num-pill">第 {displayNum} 题</span>
                          <div className="topbar-group">
                          <button className="btn btn-sm btn-subtle" onClick={() => setActive(null)}>收起</button>
                          {variantButton}
                          <span className="muted">分值</span>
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
                            {questionActions}
                            <button className="btn btn-sm" onClick={() => {
                              const next = edit.addQuestion(doc, sec.id, grp.id, undefined, qIdx);
                              const id = next.sections[sIdx].groups[gIdx].questions[qIdx + 1].id;
                              onChange(next);
                              setActive(id);
                              onHighlight(id);
                            }}>在此题后加一题</button>
                            {!edit.hasMaterial(grp) && !showExtras && !/reading|cloze/.test(sec.section_type) &&
                              <button className="btn btn-sm" onClick={() => setMaterial(grp.id)}>为本组加材料</button>}
                          </div>
                        </div>

                        <label className="field-label">题干（支持 $...$ 行内公式与 $$...$$ 独立公式）</label>
                        <textarea
                          aria-label="题干"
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
                            <div className="options-grid">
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
                                    const arr = e.target.value ? e.target.value.split(/[；;]/) : [];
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
                          {q.options.length < 8 && !isTrueFalseQuestion(q, sec.section_type) && (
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
                            onClick={() => onChange(edit.addSubpart(doc, sec.id, grp.id, q.id))}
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
                              placeholder={isTrueFalseQuestion(q, sec.section_type) ? "如 正确 / 错误 或 √ / ×" : "如 A 或 x = 2"}
                              onChange={(e) => {
                                const raw = e.target.value;
                                const arr = raw ? raw.split(/[；;]/) : [];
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
                              aria-label="作答行数"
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

                        {/* 题图上传 / 绘制题图 / 表格 */}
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
                            disabled={offlineMode}
                            title={
                              offlineMode
                                ? "离线模式暂不支持绘制题图，请使用「上传题图」"
                                : "选择示例，绘制几何图或函数图"
                            }
                            onClick={() => {
                              if (offlineMode) return;
                              setDiagramTargetQid(diagramTargetQid === q.id ? null : q.id);
                            }}
                          >
                            {offlineMode ? "绘制题图（需联网）" : "绘制题图"}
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
                            <details>
                              <summary>调整图形细节</summary>
                              <textarea
                                aria-label="图形细节"
                                className="textarea mono-textarea"
                                rows={4}
                                value={diagramSpecText}
                                onChange={(e) => setDiagramSpecText(e.target.value)}
                              />
                            </details>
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

                  {!grp.questions.length && <button
                    type="button"
                    className="btn btn-sm"
                    style={{ marginTop: 8 }}
                    onClick={() => {
                      const next = edit.addQuestion(doc, sec.id, grp.id);
                      const id = next.sections[sIdx].groups[gIdx].questions[grp.questions.length].id;
                      onChange(next);
                      setActive(id);
                      onHighlight(id);
                    }}
                  >
                    + 添加第一题
                  </button>}
                </div>
              );
            })}

            <div className="field-row" style={{ marginTop: 10, marginBottom: 0 }}>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  const next = edit.addGroup(doc, sec.id);
                  const id = next.sections[sIdx].groups[sec.groups.length].id;
                  onChange(next);
                  setMaterial(id);
                  onHighlight(id);
                }}
              >
                ＋ 新增材料题组
              </button>
            </div>
          </div>
        );
      })}

    </div>
  );
}
