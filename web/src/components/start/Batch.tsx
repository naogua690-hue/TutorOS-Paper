import {useEffect,useRef,useState} from "react";
import {planPaper,unitPrompt,type PaperJob} from "../../../../packages/paper-core/src/generation/planner";
import {assemble,checkUnit,priorEnglishPassages} from "../../../../packages/paper-core/src/generation/assembler";
import {execute,requestUnit} from "../../../../packages/paper-core/src/generation/executor";
import type {PaperSpec} from "../../../../packages/paper-core/src/authoring";

const key="paper.batch.v1";
const labels={running:"生成中",cancelling:"正在取消",cancelled:"已取消",partial:"部分完成",failed:"生成失败",success:"已完成"};
function restore():PaperJob|undefined {
  try {
    const j=JSON.parse(localStorage.getItem(key)||"null");
    if (!j?.spec || !j.plan?.length || !Array.isArray(j.results)) return;
    if(j.results.length===j.plan.length) j.status="success";
    if (["running","cancelling"].includes(j.status)) j.status=j.results.length?"partial":"cancelled";
    return j;
  } catch {return}
}

export function Batch({spec,canStart,connected,busy,working,review}:{
  spec:PaperSpec;canStart:boolean;connected:boolean;busy:boolean;
  working:(s:string)=>void;review:(text:string,job:PaperJob)=>void;
}) {
  const [job,setJob]=useState(restore);
  const [raw,setRaw]=useState(()=>{
    try{return job?sessionStorage.getItem(key+"."+job.id+"."+job.results.length)??"":""
    }catch{return ""}
  });
  useEffect(()=>{
    if(!job)return;
    try{
      const draftKey=key+"."+job.id+"."+job.results.length;
      if(raw)sessionStorage.setItem(draftKey,raw);
      else sessionStorage.removeItem(draftKey);
    }catch{setNote("无法暂存未完成的原稿，请勿刷新。")}
  },[raw,job?.id,job?.results.length]);
  const [note,setNote]=useState("");
  const [stale,setStale]=useState(false);
  const superseded=useRef(false);
  useEffect(()=>{
    function updated(e:StorageEvent){
      if(e.key===key){superseded.current=true;setStale(true);abort.current?.abort()}
    }
    window.addEventListener("storage",updated);
    return ()=>window.removeEventListener("storage",updated);
  },[]);
  const abort=useRef<AbortController|null>(null);
  useEffect(()=>()=>abort.current?.abort(),[]);
  function save(j:PaperJob) {
    if(superseded.current)return;
    setJob(j);
    try {
      const stored=restore();
      if(stored && (stored.id!==j.id || stored.results.length>j.results.length)) {setStale(true);return}
      localStorage.setItem(key,JSON.stringify(j))
    }
    catch {setNote("本机空间不足，进度仅保留在本页，请勿刷新。")}
  }
  if(stale) return <p role="alert">其他标签页已更新分段任务，请刷新后继续。</p>;
  if (!job) return canStart?<div className="waveBox">
    <button className="btn" disabled={busy} onClick={()=>{
      try {save({...planPaper(spec),status:"partial"})}catch(e){setNote((e as Error).message)}
    }}>锁定蓝图，分段出卷</button> {note}
  </div>:null;
  const unit=job.plan[job.results.length];
  async function run(j:PaperJob) {
    if (abort.current || busy) return;
    const c=new AbortController();
    abort.current=c;
    working("正在分段出卷…");setNote("");
    const copy=structuredClone(j);
    try {
      await execute(copy,async (unit,signal)=>{
        const saved=restore();
        if(saved && (saved.id!==j.id || saved.results.length!==copy.results.length)) throw Error("进度已变化，请刷新页面。");
        const text=await requestUnit(unitPrompt(copy),copy.spec.subject,signal,priorEnglishPassages(copy),()=>{
          if(copy.vocabularyRetryUsed || superseded.current) return false;
          copy.vocabularyRetryUsed=true;
          save({...copy});
          return !superseded.current;
        },setRaw,unit);
        signal.throwIfAborted();
        setRaw(text);
        const accepted=checkUnit(copy,text);
        setRaw("");
        return accepted;
      },snapshot=>save({...copy,...snapshot}),c.signal);
    }finally{abort.current=null;working("")}
  }
  return <div className="waveBox" aria-label="分段出卷">
    <strong role="status">{job.results.length===0&&job.status==="partial"?"蓝图已锁定":labels[job.status]} · {job.results.length}/{job.plan.length} {unit?.title}</strong>
    <details><summary>本机保存的要求与片段</summary>
      <pre>{job.spec.requirement}</pre>
      {job.results.map((s,i)=><pre key={i}>{s}</pre>)}
    </details>
    {abort.current?<><button className="btn" onClick={()=>abort.current?.abort()}>取消生成</button>
      <small>停止后续请求并忽略迟到的结果。已发出的请求仍可能计费。</small></>:
    <fieldset disabled={busy}>
    {unit?<>
      <p>{unit.count} 题，共 {unit.points} 分。可逐段回填，或将锁定的要求和参考材料按大题发送给已连接的 AI，每段单独计费。</p>
      <button className="btn" disabled={!connected||!!raw} onClick={()=>void run(job)}>{job.results.length?"从此段继续":"按大题依次生成"}</button>
      <button className="btn" onClick={()=>navigator.clipboard.writeText(unitPrompt(job,true)).then(()=>setNote("已复制本段要求")).catch(()=>setNote("请展开要求手动复制"))}>复制本段要求</button>
      <details><summary>查看本段要求</summary><pre>{unitPrompt(job,true)}</pre></details>
      <textarea className="textarea" aria-label="本段试题" placeholder="在这里回填本段试题，含大题、题号、分值与答案" value={raw} onChange={e=>setRaw(e.target.value)}/>
      {raw&&<button className="btn" onClick={()=>{if(confirm("放弃当前未保存的片段？")){setRaw("");setNote("")}}}>清空本段原稿</button>}
      <button className="btn" disabled={!raw.trim()} onClick={()=>{
        try {
          const results=[...job.results,checkUnit(job,raw)];
          sessionStorage.removeItem(key+"."+job.id+"."+job.results.length);
          setNote("");setRaw("");save({...job,results,error:undefined,status:results.length===job.plan.length?"success":"partial"});
        } catch(e){setNote((e as Error).message)}
      }}>保存本段</button>
    </>:<button className="btn" onClick={()=>{try{review(assemble(job),job)}catch(e){setNote((e as Error).message)}}}>合并并复核整卷</button>}
    <button className="btn" onClick={()=>{
      if(confirm("清除这次分段进度？已存入卷库的试卷会保留。")) {
        sessionStorage.removeItem(key+"."+job.id+"."+job.results.length);
        localStorage.removeItem(key);setJob(undefined);setRaw("");setNote("");
      }
    }}>清除进度</button>
    </fieldset>}
    <div role="status">{note||job.error}</div>
  </div>;
}
