import { useRef, useState } from "react";
import { buildAiQuestionPrompt } from "../../../packages/paper-core/src/prompt";
import type { AiPromptOptions } from "../../../packages/paper-core/src/types";
import { SECTION_TYPE_OPTIONS, SUBJECT_OPTIONS } from "../constants";

export function PromptDialog({ subjectId, grade, onPaste }: {
  subjectId: string;
  grade?: string;
  onPaste: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const output = useRef<HTMLTextAreaElement>(null);
  const [options, setOptions] = useState<AiPromptOptions>({ subjectId, grade, topic: "" });
  const [feedback, setFeedback] = useState("");
  function change(patch: Partial<AiPromptOptions>) {
    setOptions(prev => ({ ...prev, ...patch }));
    setFeedback("");
  }
  const prompt = buildAiQuestionPrompt(options);
  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setFeedback("已复制");
    } catch {
      output.current?.select();
      setFeedback(document.execCommand("copy") ? "已复制" : "已选中，请手动复制");
    }
  }
  return <>
    <button className="btn btn-sm btn-subtle" onClick={() => {
      change({ subjectId, grade });
      dialog.current?.showModal();
    }}>AI 出题提示词</button>
    <dialog ref={dialog} aria-label="AI 出题提示词" className="prompt-dialog">
      <div className="modal-header">AI 出题提示词</div>
      <div className="modal-body">
        <p>复制到外部 AI 出题，再把生成的试题粘贴回来。</p>
        <div className="field-row">
          <label>学科 <select className="select" value={options.subjectId} onChange={e => change({ subjectId: e.target.value })}>
            {SUBJECT_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select></label>
          <label>题型 <select className="select" value={options.sectionType ?? "choice"} onChange={e => change({ sectionType: e.target.value })}>
            {SECTION_TYPE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select></label>
          <label>题量 <input className="input" type="number" min="1" max="30" value={options.questionCount ?? ""}
            placeholder="5" onChange={e => change({ questionCount: e.target.value ? Math.max(1, Math.min(30, Math.trunc(+e.target.value))) : undefined })} /></label>
          <label>难度 <select className="select" value={options.difficulty ?? "中等"} onChange={e => change({ difficulty: e.target.value as AiPromptOptions["difficulty"] })}>
            <option>基础</option><option>中等</option><option>提高</option>
          </select></label>
        </div>
        <input className="input" aria-label="主题" placeholder="知识点或主题，如一元二次方程" value={options.topic} onChange={e => change({ topic: e.target.value })} />
        <textarea ref={output} className="textarea" aria-label="出题提示词" rows={10} readOnly value={prompt} />
      </div>
      <div className="modal-footer">
        <span role="status">{feedback}</span>
        <button className="btn" onClick={() => dialog.current?.close()}>关闭</button>
        <button className="btn" onClick={() => { dialog.current?.close(); onPaste(); }}>去粘贴导入</button>
        <button className="btn btn-primary" onClick={copy}>复制提示词</button>
      </div>
    </dialog>
  </>;
}
