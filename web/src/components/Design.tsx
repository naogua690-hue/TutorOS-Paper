export type Plan={count?:number;points?:number;goal:string;evidence:string;steps:string[];question:string;choices:string[];mode:string}

export async function designRequest(task:string,data:object){
  const r=await fetch("/api/design/"+task,{method:"POST",headers:{"Content-Type":"application/json","X-Paper-Action":task},body:JSON.stringify(data)})
  if(!r.ok){
    const msg=await r.json().catch(()=>({}))
    throw Error(r.status===404?"请重启新版 Paper 服务。":typeof msg.detail==="string"?msg.detail:"暂时无法完成，输入已保留。")
  }
  return r
}

export function planText(plan:Plan){
  return ["学生要做到："+plan.goal,"从作答中观察："+plan.evidence,"练习安排："+plan.steps.join("\n"),
    "这些是命题建议，按老师最终范围调整。示范、对照和诊断均须包含在指定题量内，每道小题只安排一次主要作答。"].filter(Boolean).join("\n")
}

export function PlanNote({value,onChange,answer,respond}:{value:Plan;onChange:(v:Plan)=>void;answer:string;respond:(s:string)=>void}){
  return <section className="lessonNote" aria-label="命题安排">
    <small>{value.mode||"练习"} · 内容可修改</small>
    {value.question&&<div className="lessonAsk">
      <strong>{value.question}</strong>
      <div>{value.choices.map((s,i)=><button key={i} aria-pressed={answer===s} onClick={()=>respond(s)}>{s}</button>)}</div>
      <input aria-label="补充说明" value={answer} placeholder="也可以自己写一句" onChange={e=>respond(e.target.value)}/>
      <button onClick={()=>respond("暂不限定具体单元，先按已知范围做通用诊断。不要猜教材或虚构原题。")}>按已知范围先做诊断</button>
    </div>}
    <div className="designLimits">{(["count","points"] as const).map(k=><label key={k}>{k==="count"?"全卷题数":"全卷总分"}
      <input type="number" min="1" max="10000" step="1" placeholder="自动安排" value={value[k]??""}
        onChange={e=>onChange({...value,[k]:e.target.value?Number(e.target.value):undefined})}/></label>)}</div>
    <label>想让学生做到<textarea rows={2} value={value.goal} onChange={e=>onChange({...value,goal:e.target.value})}/></label>
    <label>批改时看哪里<textarea rows={2} value={value.evidence} onChange={e=>onChange({...value,evidence:e.target.value})}/></label>
    <label>这次怎么练<textarea rows={5} value={value.steps.join("\n")} onChange={e=>onChange({...value,steps:e.target.value.split("\n")})}/></label>
  </section>
}
