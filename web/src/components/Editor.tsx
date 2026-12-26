import { importHint, removeBlockIssue } from "../../../packages/paper-core/src/importHints";
import type { PaperDocument } from "../../../contracts/types";
import { SECTION_TYPE_OPTIONS } from "../constants";
import * as edit from "../../../packages/paper-core/src/document";
import { type EditorProps, useEditor } from "./editor/useEditor";
import { GroupEditor } from "./editor/GroupEditor";

export function Editor(props: EditorProps) {
  const editor = useEditor(props);
  const {
    destinations, doc, highlightedId, issues, jumpToEntity, numbering, onChange, onHighlight,
    setMaterial, setShowSources, setTargets, showSources, targets, updateSection,
  } = editor;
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

            {sec.groups.map((grp, gIdx) => (
              <GroupEditor key={grp.id} {...{ editor, sec, sIdx, grp, gIdx }} />
            ))}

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
