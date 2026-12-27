import { Replacement } from "./Replacement";
import { resolveQuestionScore } from "../../../../packages/paper-core/src/numbering";
import { MathText } from "../MathText";
import { renderMedia } from "../Preview";
import type { OptionKey, PaperSection, Question, QuestionGroup, QuestionPart } from "../../../../contracts/types";
import { DIAGRAM_PRESETS } from "../../constants";
import { isBinaryTfOptions, isTrueFalseQuestion, normalizeTrueFalseStem } from "../../../../packages/paper-core/src/constants";
import type { EditorState } from "./useEditor";
import { MediaEditorList } from "./MediaEditorList";
import { SubpartEditor } from "./SubpartEditor";
import * as edit from "../../../../packages/paper-core/src/document";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D", "E", "F", "G", "H"];

interface QuestionProps {
  editor: EditorState;
  sec: PaperSection;
  sIdx: number;
  grp: QuestionGroup;
  gIdx: number;
  q: Question;
  qIdx: number;
  showExtras?: boolean;
}

export function QuestionEditor({ editor, sec, sIdx, grp, gIdx, q, qIdx, showExtras }: QuestionProps) {
  const {
    active, diagramError, diagramSpecText, diagramTargetQid, doc, handleImageUpload,
    handleRenderDiagram, highlightedId, numbering, offlineMode, onChange, onDelete, onHighlight,
    onVariant, pointerDown, setActive, setDiagramError, setDiagramSpecText, setDiagramTargetQid,
    setMaterial, showKeys, updateQuestion, uploadingId,
  } = editor;
  const displayNum = numbering.questionNoById[q.id];
  const essay = q.qtype==="writing" || sec.section_type==="writing";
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
          <strong>答案　</strong><MathText text={q.answers.join("；")||(q.subparts.some(p=>p.answers.length) ? "" : "待补充")}/>
          {q.subparts.map((part,i)=>part.answers.length>0 && <div key={part.id}>（{i+1}）<MathText text={part.answers.join("；")}/></div>)}
          {q.explanation&&<div><MathText text={q.explanation}/></div>}
            {q.rubric.map((line,i)=><div key={i}>{i===0&&<strong>评分　</strong>}<MathText text={line}/></div>)}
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
        // Disabling the AI button or switching windows moves focus to null.
        // Keep the pending reply mounted. Outside clicks are handled by useEditor.
        if (e.relatedTarget && !pointerDown.current && !e.currentTarget.contains(e.relatedTarget)) setActive(null);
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

      <Replacement key={JSON.stringify([doc.meta.id, q.id])} editor={editor} id={q.id}/>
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
            <SubpartEditor key={sp.id} {...{ sp, spIdx, sIdx, gIdx, qIdx, updateQuestion }} />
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
          {essay ? <label className="field-label">参考范文
            <textarea aria-label="参考范文" className="textarea" rows={5} value={q.answers.join("\n")}
              onChange={e=>updateQuestion(sIdx,gIdx,qIdx,cur=>({...cur,answers:e.target.value?[e.target.value]:[]}))}/>
          </label> : <>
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
          </>}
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

      {(!q.options.length || q.rubric.length>0) && <details>
        <summary>编辑评分要点{q.rubric.length>0 ? "（"+q.rubric.length+" 条）":""}</summary>
        <textarea aria-label="评分要点" className="textarea" rows={4}
          placeholder="每行一条，保留分值和给分条件" value={q.rubric.join("\n")}
          onChange={e=>updateQuestion(sIdx,gIdx,qIdx,cur=>({...cur,rubric:e.target.value?e.target.value.split("\n"):[]}))}/>
      </details>}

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
          <div className="field-row" style={{ marginBottom: 6, flexWrap:"wrap" }}>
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
}
