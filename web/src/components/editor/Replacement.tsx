import {useEffect,useRef,useState} from "react";
import {lockQuestion,replaceLocked,coupled,locateQuestion} from "../../../../packages/paper-core/src/generation/patches";
import {createJob} from "../../../../packages/paper-core/src/generation/jobs";
import {execute,requestUnit} from "../../../../packages/paper-core/src/generation/executor";
import {parseDraft} from "../PasteImport";
import type {EditorState} from "./useEditor";
import type {PaperDocument, Question, CheckIssue} from "../../../../contracts/types";
import {checkRepairDraft, requestRepair} from "../../api";
import {
  answerLines, applyRepair, assertCurrent, beginRepair, canEditAnswers, repairHints, fieldLabels, independent, parseRepairText,
  repairPrompt, repairRequests, type Repair, type RepairMode, type TeacherField,
} from "../../../../packages/paper-core/src/authoring/questionRepair";
import {knownQuestionScore} from "../../../../packages/paper-core/src/numbering";

function GroupReplacement({editor,id}:{editor:EditorState;id:string}) {
  const {doc,offlineMode,onChange}=editor;
  const [lock,setLock]=useState<ReturnType<typeof lockQuestion>>();
  const [raw,setRaw]=useState("");
  const [candidate,setCandidate]=useState<PaperDocument>();
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  if (!lock) return <button className="btn btn-sm" onClick={()=>setLock(lockQuestion(doc,id))}>整组换题</button>;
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

type Preview = {patch: unknown; candidate: Question; hints: string[]};
const teacherFields: TeacherField[] = ["answers","explanation","rubric"];

function showField(q: Question, key: Repair["fields"][number]) {
  if (key === "options") return q.options.map(o=>o.key+". "+o.text).join("\n");
  const value = key==="answers" ? answerLines(q) : q[key];
  return (typeof value === "string" ? value : value.join("\n")) || "（空）";
}

const HARD_BLOCK_REPAIR_CODES = new Set([
  "rubric_score_mismatch",
  "declared_total_score_mismatch",
  "parse_loss",
  "option_conflict",
  "mixed_editions",
]);

async function checkBeforeApply(
  original: PaperDocument,
  next: PaperDocument,
  task: Repair,
  signal: AbortSignal,
): Promise<{issues: CheckIssue[]; softWarnings: string[]}> {
  const [before, after] = await Promise.all([original,next].map(d=>checkRepairDraft(d,signal)));
  const matchedUnready = after.unready_items.filter(item=>
    !before.unready_items.some(b=>b.code===item.code && b.question_id===item.question_id && b.message===item.message)
    || (item.question_id===task.id && (task.mode==="replace" ||
        (task.fields.includes("rubric") && item.code.startsWith("rubric_")))));
  const hardItem = matchedUnready.find(item=>HARD_BLOCK_REPAIR_CODES.has(item.code));
  if (hardItem) throw Error(hardItem.message);
  const error = after.issues.find(i=>i.level==="error" && !before.issues.some(old=>
    old.entity_id===i.entity_id && old.code===i.code && old.message===i.message));
  if (error) throw Error(error.message);
  const softWarnings = matchedUnready.map(item=>item.message);
  return {issues: after.issues, softWarnings};
}

export function Replacement({editor,id}:{editor:EditorState;id:string}) {
  const {doc,offlineMode}=editor;
  const target = locateQuestion(doc,id);
  const [task,setTask]=useState<Repair>();
  const [raw,setRaw]=useState("");
  const [note,setNote]=useState("");
  const [preview,setPreview]=useState<Preview>();
  const [softWarnings,setSoftWarnings]=useState<string[]>([]);
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const [requests]=useState(repairRequests);
  const latest=useRef(editor);
  latest.current=editor;
  useEffect(()=>()=>requests.cancel(),[requests]);

  function clear() {
    requests.cancel();
    setBusy(false);setTask(undefined);setRaw("");setNote("");setPreview(undefined);setSoftWarnings([]);setMessage("");
  }
  function begin(mode: RepairMode) {
    clear();
    const fields: TeacherField[] = !canEditAnswers(target.q) ? ["explanation"] : ["answers","explanation"];
    if (target.q.qtype==="writing" || target.section.section_type==="writing" || target.q.rubric.length) fields.push("rubric");
    setTask(beginRepair(doc,id,mode,fields,editor.issues));
  }
  function toggle(key:TeacherField) {
    if (!task) return;
    const fields = task.fields.includes(key) ? task.fields.filter(f=>f!==key) : [...task.fields,key];
    if (!fields.length) { setMessage("至少保留一项。");return; }
    setTask({...task,fields});setPreview(undefined);setSoftWarnings([]);setMessage("");
  }

  async function inspect(api: boolean) {
    if (!task || busy) return;
    const signal = requests.start();
    setBusy(true);setPreview(undefined);setSoftWarnings([]);setMessage(api?"正在请求单题修改…":"");
    try {
      assertCurrent(doc,task);
      const patch = api ? (await requestRepair(repairPrompt(task,note,true),task.fields,signal)).patch
        : parseRepairText(task,raw);
      if (!requests.current(signal)) return;
      const {candidate,doc:proposed} = applyRepair(latest.current.doc,task,patch);
      const hints = offlineMode ? [] : repairHints((await checkRepairDraft(proposed,signal)).issues,id);
      if (!requests.current(signal)) return;
      assertCurrent(latest.current.doc,task);
      setPreview({patch,candidate,hints});
      setMessage("请核对修改内容与答案依据，确认后才会写入试卷。");
    } catch(e) {
      if (requests.current(signal)) setMessage((e as Error).message);
    } finally {
      if (requests.current(signal)) setBusy(false);
    }
  }

  async function confirm(allowSoftWarnings = false) {
    if (!task || !preview || busy) return;
    const signal = requests.start();
    setBusy(true);setMessage("正在核对分值和试卷内容…");
    try {
      const next = applyRepair(doc,task,preview.patch).doc;
      let issues: CheckIssue[] = editor.issues;
      if (!offlineMode) {
        const checked = await checkBeforeApply(doc,next,task,signal);
        if (!requests.current(signal)) return;
        if (checked.softWarnings.length && !allowSoftWarnings) {
          setSoftWarnings(checked.softWarnings);
          setMessage("自动核对发现以下提醒。如您已确认内容无误，可点击“我已核对，仍要应用修改”。");
          return;
        }
        issues = checked.issues;
      }
      if (!requests.current(signal)) return;
      const current = latest.current;
      assertCurrent(current.doc,task);
      const merged = applyRepair(current.doc,task,preview.patch).doc;
      if (JSON.stringify(merged.sections)!==JSON.stringify(next.sections) ||
          current.doc.meta.title!==doc.meta.title ||
          JSON.stringify(current.doc.unparsed_blocks)!==JSON.stringify(doc.unparsed_blocks))
        throw Error("核对期间试卷已变化，已保留候选，请重新确认。");
      current.onChange(merged,issues);
      clear();
      setMessage(offlineMode?"已应用，本地仅检查结构。正式印发前请在桌面复检。":"已应用修改，可撤销。");
    } catch(e) {
      if (requests.current(signal)) {
        setSoftWarnings([]);
        setMessage((e as Error).message);
      }
    } finally {
      if (requests.current(signal)) setBusy(false);
    }
  }

  if (!task) return <>
    <div className="field-row" style={{flexWrap:"wrap"}}>
      <button type="button" className="btn btn-sm" onClick={()=>begin("teacher")}>补改答案、解析或评分</button>
      {independent(target) && knownQuestionScore(target.q,target.section)!==null &&
        <button type="button" className="btn btn-sm" onClick={()=>begin("replace")}>换一道同类题</button>}
    </div>
    {coupled(target.section,target.group) && <GroupReplacement editor={editor} id={id}/>}
    {message && <div role="status">{message}</div>}
  </>;
  const prompt = repairPrompt(task,note,false);
  return <div className="waveBox" style={{minWidth:0,overflowWrap:"anywhere"}}>
    <strong>第 {task.no} 题 · {task.mode==="teacher"?"仅更新勾选的教师内容":"换一道同类题"}
      {task.points!==null && " · 保留 "+task.points+" 分"}</strong>
    {task.mode==="teacher" && <div className="field-row" style={{flexWrap:"wrap"}}>
      {teacherFields.filter(k=>k!=="rubric" || !task.q.options.length || task.q.rubric.length).map(k=><label key={k}><input type="checkbox" disabled={busy || (k==="answers" && !canEditAnswers(task.q))}
        checked={task.fields.includes(k)} onChange={()=>toggle(k)}/>{fieldLabels[k]}</label>)}
      {!!task.q.subparts.length && <small>{canEditAnswers(task.q) ? "每问答案以（1）（2）等编号开头，按原顺序用 | 分隔。" : "原答案与小问不能一一对应，请在小问中手动编辑。"}</small>}
    </div>}
    {task.hints.map((hint,i)=><p key={i}>原卷待核对　{hint}</p>)}
    <input className="input" aria-label="修改要求" placeholder="可选，例如补充其他合理答案与给分条件" disabled={busy}
      value={note} onChange={e=>{setNote(e.target.value);setPreview(undefined);setSoftWarnings([]);setMessage("")}}/>
    <details><summary>查看发送内容与回填格式</summary><div style={{whiteSpace:"pre-wrap"}}>{prompt}</div></details>
    <div className="field-row" style={{flexWrap:"wrap"}}>
      <button type="button" className="btn btn-sm" disabled={busy} onClick={async()=>{
        try {await navigator.clipboard.writeText(prompt);setMessage("已复制，粘贴 AI 回复后核对。")}
        catch {setMessage("请展开要求手动复制。")}
      }}>复制修改指令</button>
      {!offlineMode && <button type="button" className="btn btn-sm" disabled={busy}
        onClick={()=>void inspect(true)}>发送本题与材料给已连接 AI（可能计费）</button>}
    </div>
    <textarea className="textarea" rows={4} aria-label="局修回复" value={raw} disabled={busy}
      placeholder="粘贴外部 AI 的纯文本回复" onChange={e=>{setRaw(e.target.value);setPreview(undefined);setSoftWarnings([]);setMessage("")}}/>
    <div role="status">{message}</div>
    {softWarnings.map((warn,i)=><p key={`soft-${i}`} role="alert">待教师确认　{warn}</p>)}
    {preview?.hints.map((hint,i)=><p key={i} role="alert">候选仍需核对　{hint}</p>)}
    {preview && task.fields.map(k=><div key={k} style={{whiteSpace:"pre-wrap"}}>
      <strong>{fieldLabels[k]}</strong>
      <div className="muted">原文　{showField(task.q,k)}</div>
      <div>修改后　{showField(preview.candidate,k)}</div>
    </div>)}
    {busy ? <button type="button" className="btn" onClick={()=>{requests.cancel();setBusy(false);setMessage("已取消，原题保留。")}}>取消处理</button> :
      <div className="field-row" style={{flexWrap:"wrap"}}>
        <button type="button" className="btn" disabled={!raw.trim()} onClick={()=>void inspect(false)}>核对粘贴内容</button>
        {preview && !softWarnings.length && <button type="button" className="btn btn-primary" onClick={()=>void confirm(false)}>确认应用修改</button>}
        {preview && !!softWarnings.length && <button type="button" className="btn btn-primary" onClick={()=>void confirm(true)}>我已核对，仍要应用修改</button>}
        <button type="button" className="btn" onClick={clear}>放弃修改</button>
      </div>}
  </div>;
}
