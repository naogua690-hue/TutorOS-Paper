import {useRef,useState} from "react"

export type Method={name:string;description:string;body:string}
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

const empty:Method={name:"",description:"",body:""}
const shelf="paper.reviewedMethods.v1"
function library():Method[]{
  try{const items=JSON.parse(localStorage.getItem(shelf)||"[]")
    return Array.isArray(items)?items.filter(m=>m&&[m.name,m.description,m.body].every(v=>typeof v==="string")):[]}
  catch{return []}
}
export function MethodDesk({model,active,choose,working}:{model:string;active?:Method;choose:(m?:Method)=>void;working:(v:boolean)=>void}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [items,setItems]=useState(library)
  const [material,setMaterial]=useState("")
  const [draft,setDraft]=useState<Method>(empty)
  const [busy,setBusy]=useState(false)
  const [msg,setMsg]=useState("")
  const [reviewed,setReviewed]=useState(false)
  function edit(next:Method){setDraft(next);setReviewed(false);setMsg("")}
  function save(next:Method[]){
    try{localStorage.setItem(shelf,JSON.stringify(next));setItems(next);return true}
    catch{setMsg("本机无法保存，请下载技能包。");return false}
  }
  async function run(author:boolean){
    if(busy)return
    setMsg("");setBusy(true);working(true)
    try{
      if(author){
        const r=await designRequest("author",{prompt:material})
        const {name,description,body}=await r.json()
        edit({name,description,body})
      }else{
        const r=await designRequest("package",draft)
        const url=URL.createObjectURL(await r.blob())
        const a=document.createElement("a");a.href=url;a.download=draft.name+".zip";a.click()
        setTimeout(()=>URL.revokeObjectURL(url),3000)
      }
    }catch(e){setMsg(e instanceof Error?e.message:"请检查本机连接。")}
    finally{setBusy(false);working(false)}
  }
  const complete=!!(draft.name.trim()&&draft.description.trim()&&draft.body.trim())
  return <>
    <button onClick={()=>dialog.current?.showModal()}>教学方法库{active?" · "+active.name:""}</button>
    {active&&<button onClick={()=>choose()}>本次不用此方法</button>}
    <dialog className="methodDesk" ref={dialog} onCancel={e=>{if(busy)e.preventDefault()}}>
      <header><strong>教学方法库</strong><button disabled={busy} onClick={()=>dialog.current?.close()}>关闭</button></header>
      <fieldset disabled={busy}>
        <p>选一个已审核的方法用于这次练习，或从好题中提炼新方法。只在当前浏览器保存已审核的文字。</p>
        {items.map(m=><div className="methodRow" key={m.name}>
          <b>{m.name}</b> · {m.description}
          <div><button onClick={()=>{choose(m);dialog.current?.close()}}>用于本次</button>
          <button onClick={()=>edit(m)}>查看和修改</button>
          <button onClick={()=>{if(confirm("从本机移除 "+m.name+"？")&&save(items.filter(v=>v.name!==m.name))&&active?.name===m.name)choose()}}>移除</button></div>
        </div>)}
        <label>好题、反例或教学经验<textarea rows={4} value={material} onChange={e=>setMaterial(e.target.value)} placeholder="例如，同样是比较两个方案，先让学生预测，再要求用数据解释为什么改变了选择。"/></label>
        {model?<><p>请先去掉个人信息。提炼时只发送上方材料，调用一次 AI。</p>
          <button className="stamp" disabled={!material.trim()} onClick={()=>{if(!draft.body||confirm("用新草稿替换编辑区的内容？"))void run(true)}}>提炼教学方法 · 计费</button></>:<p>连接本机 AI 后可自动提炼，也可以直接填写下方内容。</p>}
        <label>技能名<input value={draft.name} placeholder="如 compare-evidence" onChange={e=>edit({...draft,name:e.target.value})}/></label>
        <label>何时使用<input value={draft.description} onChange={e=>edit({...draft,description:e.target.value})}/></label>
        <label>方法草稿<textarea rows={8} value={draft.body} onChange={e=>edit({...draft,body:e.target.value})}/></label>
        <label><input type="checkbox" checked={reviewed} onChange={e=>setReviewed(e.target.checked)}/> 我已检查方法、例子和适用范围，同意存入本机</label>
        <button disabled={!complete||!reviewed} onClick={()=>{
          if(items.some(m=>m.name===draft.name)&&!confirm("替换同名方法？"))return
          if(save([draft,...items.filter(m=>m.name!==draft.name)])){
            setMsg("已保存。点「用于本次」才会加入命题要求。");dialog.current?.scrollTo(0,0)
          }
        }}>保存到方法库</button>
        <button disabled={!complete} onClick={()=>run(false)}>下载技能包</button>
        <div role="status">{busy?"正在处理…":msg}</div>
      </fieldset>
    </dialog>
  </>
}
