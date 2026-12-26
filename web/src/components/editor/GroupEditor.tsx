import { resolvePassageBlanks } from "../../../../packages/paper-core/src/numbering";
import { MathText } from "../MathText";
import { renderMedia } from "../Preview";
import type { PaperSection, QuestionGroup } from "../../../../contracts/types";
import type { EditorState } from "./useEditor";
import { MediaEditorList } from "./MediaEditorList";
import { QuestionEditor } from "./QuestionEditor";
import * as edit from "../../../../packages/paper-core/src/document";

interface GroupProps {
  editor: EditorState;
  sec: PaperSection;
  sIdx: number;
  grp: QuestionGroup;
  gIdx: number;
}

export function GroupEditor({ editor, sec, sIdx, grp, gIdx }: GroupProps) {
  const {
    doc, expandedGroupExtras, handleImageUpload, highlightedId, material, numbering, onChange,
    onHighlight, setActive, setExpandedGroupExtras, setMaterial, updateGroup, uploadingId,
  } = editor;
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
      {grp.questions.map((q, qIdx) => (
        <QuestionEditor key={q.id} {...{ editor, sec, sIdx, grp, gIdx, q, qIdx, showExtras }} />
      ))}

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
}
