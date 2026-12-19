import { useRef, useState } from "react";
import {
  AI_BLUEPRINT_PRESETS,
  buildAiQuestionPrompt,
} from "../../../packages/paper-core/src/prompt";
import type {
  AiPromptMode,
  AiPromptOptions,
  AiPromptSectionSpec,
} from "../../../packages/paper-core/src/types";
import { SECTION_TYPE_OPTIONS, SUBJECT_OPTIONS } from "../constants";

const DEFAULT_BLUEPRINT: AiPromptSectionSpec[] = [
  { sectionType: "choice", count: 4, scoreEach: 4 },
  { sectionType: "fill", count: 2, scoreEach: 4 },
  { sectionType: "solution", count: 2, scoreEach: 10 },
];

export function PromptDialog({ subjectId, grade, onUse, onPaste }: {
  subjectId: string;
  grade?: string;
  onUse: (s:string,id:string)=>void;
  onPaste: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const output = useRef<HTMLTextAreaElement>(null);
  const [options, setOptions] = useState<AiPromptOptions>({
    mode: "single",
    subjectId,
    grade,
    topic: "",
    sectionType: "choice",
    questionCount: 5,
    difficulty: "中等",
    sections: DEFAULT_BLUEPRINT,
    referenceMaterial: "",
    extraRequirements: "",
  });
  const [feedback, setFeedback] = useState("");

  function change(patch: Partial<AiPromptOptions>) {
    setOptions(prev => ({ ...prev, ...patch }));
    setFeedback("");
  }

  const mode: AiPromptMode = options.mode ?? "single";
  const sections = options.sections ?? DEFAULT_BLUEPRINT;
  const prompt = buildAiQuestionPrompt(options);

  function updateBlueprintRow(index: number, patch: Partial<AiPromptSectionSpec>) {
    const next = sections.map((row, idx) => (idx === index ? { ...row, ...patch } : row));
    change({ sections: next });
  }

  function addBlueprintRow() {
    if (sections.length >= 6) return;
    change({ sections: [...sections, { sectionType: "short_answer", count: 2, scoreEach: 5 }] });
  }

  function removeBlueprintRow(index: number) {
    if (sections.length <= 1) return;
    change({ sections: sections.filter((_, idx) => idx !== index) });
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setFeedback("已复制提示词");
    } catch {
      output.current?.select();
      setFeedback(document.execCommand("copy") ? "已复制提示词" : "已选中，请手动复制");
    }
  }

  return <>
    <button
      type="button"
      className="btn btn-sm btn-subtle"
      onClick={() => {
        change({ subjectId, grade });
        dialog.current?.showModal();
      }}
    >
      精细组卷
    </button>
    <dialog ref={dialog} aria-label="精细组卷" className="prompt-dialog">
      <div className="modal-header">精细组卷</div>
      <div className="modal-body">
        <p>复制到常用 AI（DeepSeek / 豆包 / ChatGPT / Gemini）出题，再直接粘贴回工作区排版。</p>

        <div className="topbar-group" style={{ marginBottom: 10 }}>
          {([
            ["single", "按题型出题"],
            ["blueprint", "整卷组合"],
            ["adapt", "原题变式"],
          ] as const).map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`btn btn-sm ${mode === key ? "btn-primary" : ""}`}
              onClick={() => change({ mode: key })}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="field-row">
          <label>学科 <select className="select" value={options.subjectId} onChange={e => change({ subjectId: e.target.value })}>
            {SUBJECT_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select></label>
          {mode !== "blueprint" && (
            <>
              <label>题型 <select className="select" value={options.sectionType ?? "choice"} onChange={e => change({ sectionType: e.target.value })}>
                {SECTION_TYPE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select></label>
              <label>题量 <input className="input" type="number" min="1" max="30" value={options.questionCount ?? ""}
                placeholder="5" onChange={e => change({ questionCount: e.target.value ? Math.max(1, Math.min(30, Math.trunc(+e.target.value))) : undefined })} /></label>
            </>
          )}
          <label>难度 <select className="select" value={options.difficulty ?? "中等"} onChange={e => change({ difficulty: e.target.value as AiPromptOptions["difficulty"] })}>
            <option>基础</option><option>中等</option><option>提高</option>
          </select></label>
        </div>

        <input
          className="input"
          aria-label="主题"
          placeholder="知识点或主题，如一元二次方程 / 校园环保阅读"
          value={options.topic}
          onChange={e => change({ topic: e.target.value })}
        />

        {mode === "blueprint" && (
          <div style={{ marginBottom: 10 }}>
            <div className="topbar-group" style={{ marginBottom: 6, flexWrap: "wrap" }}>
              {AI_BLUEPRINT_PRESETS.map(preset => (
                <button
                  key={preset.id}
                  type="button"
                  className="btn btn-sm btn-subtle"
                  onClick={() => change({ sections: preset.sections.map(s => ({ ...s })) })}
                >
                  {preset.label}
                </button>
              ))}
              <button type="button" className="btn btn-sm" onClick={addBlueprintRow}>+ 加大题</button>
            </div>
            {sections.map((row, idx) => (
              <div key={idx} className="field-row" style={{ marginBottom: 6 }}>
                <select
                  className="select"
                  aria-label={`大题 ${idx + 1} 题型`}
                  value={row.sectionType}
                  onChange={e => updateBlueprintRow(idx, { sectionType: e.target.value })}
                >
                  {SECTION_TYPE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <input
                  className="input"
                  type="number"
                  min="1"
                  max="30"
                  aria-label={`大题 ${idx + 1} 题量`}
                  value={row.count}
                  onChange={e => updateBlueprintRow(idx, { count: Math.max(1, Math.min(30, Math.trunc(+e.target.value || 1))) })}
                />
                {sections.length > 1 && (
                  <button type="button" className="btn btn-sm btn-subtle" onClick={() => removeBlueprintRow(idx)}>删</button>
                )}
              </div>
            ))}
          </div>
        )}

        {mode === "adapt" && (
          <textarea
            className="textarea"
            aria-label="参考原题或材料"
            rows={4}
            style={{ marginBottom: 10 }}
            placeholder="粘贴参考原题、学生错题或阅读短文，AI 将生成同考点原创变式..."
            value={options.referenceMaterial ?? ""}
            onChange={e => change({ referenceMaterial: e.target.value })}
          />
        )}

        <input
          className="input"
          aria-label="补充要求"
          placeholder="补充要求（可选），如：贴近浙江中考风格、不要超纲、融入生活情境"
          value={options.extraRequirements ?? ""}
          onChange={e => change({ extraRequirements: e.target.value })}
        />

        <textarea ref={output} className="textarea" aria-label="出题提示词" rows={10} readOnly value={prompt} />
      </div>
      <div className="modal-footer">
        <span role="status">{feedback}</span>
        <button type="button" className="btn" onClick={() => dialog.current?.close()}>关闭</button>
        <button type="button" className="btn" onClick={() => { dialog.current?.close(); onPaste(); }}>去粘贴导入</button>
        <button type="button" className="btn btn-primary" onClick={()=>{dialog.current?.close();onUse(prompt,options.subjectId)}}>使用这份要求</button>
        <button type="button" className="btn" onClick={copy}>复制提示词</button>
      </div>
    </dialog>
  </>;
}
