import {useEffect,useRef,useState} from "react";
import {lockQuestion,replaceLocked} from "../../../../packages/paper-core/src/generation/patches";
import {createJob} from "../../../../packages/paper-core/src/generation/jobs";
import {execute,requestUnit} from "../../../../packages/paper-core/src/generation/executor";
import {parseDraft} from "../PasteImport";
import type {EditorState} from "./useEditor";
import type {PaperDocument} from "../../../../contracts/types";

export function Replacement({editor,id}:{editor:EditorState;id:string}) {
  const {doc,offlineMode,onChange}=editor;
  const [lock,setLock]=useState<ReturnType<typeof lockQuestion>>();
  const [raw,setRaw]=useState("");
  const [candidate,setCandidate]=useState<PaperDocument>();
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  if (!lock) return <button className="btn btn-sm" onClick={()=>setLock(lockQuestion(doc,id))}>原位换题</button>;
  const prompt=lock.prompt;
  async function preview(api:boolean) {
    const c=new AbortController();
    controller.current=c;
    setBusy(true);setMessage("");setCandidate(undefined);
    await execute(createJob<string,PaperDocument>([prompt]),async (input,signal)=>{
      const text=api?await requestUnit(input+"\n输出含 title、sections 的 JSON；每个 section 含 name、type、points、questions，每题含 stem、answer、explanation，选择题附 options 数组。整组时提供 passage 和需要的 word_bank 数组。",doc.meta.subject_id,signal):raw;
      signal.throwIfAborted();
      setRaw(text);
      const {draft}=await parseDraft(text,{subject_id:doc.meta.subject_id,entry:"paste",...doc.meta.print_profile},offlineMode);
      replaceLocked(doc,lock!,draft);
      return draft;
    },state=>{
      if(state.status==="success") setCandidate(state.results[0]);
      if(state.error) setMessage(state.error);
      if(state.status==="cancelled") setMessage("已取消，原题保留。");
    },c.signal);
    setBusy(false);
  }
  return <div className="waveBox">
    <strong>{lock.whole?"整组替换 · 含材料与选项":"只换本题 · 共享材料保持不变"}</strong>
    <details><summary>查看换题要求</summary><pre>{prompt}</pre></details>
    <button className="btn" disabled={busy} onClick={()=>navigator.clipboard.writeText(prompt+"\n按纯文本返回，题号从 1. 开始，答案：、解析：独立成行。如需整组，用“大题：名称 | 题型代码 | 每题分值”开头，备选词：用竖线分隔。材料：与材料结束单独成行，题目后写组结束。").then(()=>setMessage("已复制")).catch(()=>setMessage("请展开要求手动复制"))}>复制换题要求</button>
    {!offlineMode&&<button className="btn" disabled={busy} onClick={()=>void preview(true)}>发送原题与材料给已连接 AI（可能计费）</button>}
    <textarea className="textarea" aria-label="候选原文" rows={5} disabled={busy} value={raw} placeholder="1. 新题干，另起一行写答案：…" onChange={e=>{setRaw(e.target.value);setCandidate(undefined);setMessage("")}}/>
    {busy?<button className="btn" onClick={()=>controller.current?.abort()}>取消生成</button>:<>
      <button className="btn" disabled={!raw.trim()} onClick={()=>void preview(false)}>核对候选</button>
      {candidate&&<button className="btn" onClick={()=>{
        try {onChange(replaceLocked(doc,lock,candidate));setLock(undefined);setCandidate(undefined);setMessage("");setRaw("")}
        catch(e){setMessage((e as Error).message)}
      }}>{lock.whole?"确认替换整组":"确认替换本题"}</button>}
      <button className="btn" onClick={()=>{setLock(undefined);setCandidate(undefined);setRaw("");setMessage("")}}>放弃换题</button>
    </>}
    {candidate&&<p>将按上方候选替换，保留原题分值。原题附图随题替换，请核对配图。</p>}
    <div role="status">{message}</div>
  </div>;
}
