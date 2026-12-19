import { useEffect, useRef, useState } from "react"
import type { PaperDocument, PaperListItem, PrintProfile, ParseResponse } from "../../../contracts/types"
import { parseDraft } from "./PasteImport"
import { getSubjectQualityRules } from "../../../packages/paper-core/src/prompt"
import { generateEntityId } from "../../../packages/paper-core/src/document"

import { SUBJECT_OPTIONS, getSubjectLabel } from "../constants"
import { PromptDialog } from "./PromptDialog"
import { SAMPLE_MATH, SAMPLE_ENGLISH } from "./samples"

const scenes = {
  随堂小测:"刚讲完什么？例如，七年级英语刚学了一般过去时，想用五分钟看看大家会不会用。",
  专项训练:"想集中练什么？例如，二次函数的顶点式，先直接读顶点，再练配方。",
  错题变式:"希望怎么变？例如，换个情境再来三道，最后一道稍难。",
  基础补弱:"学生卡在哪里？例如，分数加减老忘记通分，先给一道例题，再出六道练习。",
  考前复习:"考哪些内容？例如，八年级英语前三单元，重点练易错的时态。",
  综合试卷:"例如，初二数学期中卷，90 分钟，100 分，最后两题拉开差距。"
}
const instructions: Record<keyof typeof scenes,string>={
  随堂小测:"优先抽查刚教过的核心内容，控制作答时间，便于快速批改。",
  专项训练:"用多种情境考同一个目标，确保每题都必须用到所练知识。",
  错题变式:"根据参考题重新命题，保留核心考点，变换语境和数据，不推测学生错因。",
  基础补弱:"先安排学生有把握的单步题，再逐步撤去提示，减少无关阅读负担。",
  考前复习:"紧扣教师给出的范围，兼顾易错点和迁移，不声称符合未经核实的官方题型。",
  综合试卷:"按时间分配各大题题量，检查分值总和，避免重复考查和前后泄题。"
}
const guides=["七年级 八年级 九年级","刚刚学完 基础薄弱 经常出错 正常巩固 想拔高","5分钟 10分钟 20分钟 40分钟"]
type Props={
  current:boolean; offline:boolean; recent:PaperListItem[]; profile:PrintProfile
  initial:"home"|"paste"|"add"; subject:string
  resume?:()=>void; open:(id:string)=>void; blank:(subject:string)=>void; back:()=>void
  done:(result:ParseResponse,mode:string)=>void; working:(busy:boolean)=>void
}
export function appendPaper(base:PaperDocument, incoming:PaperDocument){
  const part=structuredClone(incoming)
  const ids=new Map<string,string>()
  function rename(item:{id:string},prefix:string){
    const id=generateEntityId(prefix)
    ids.set(item.id,id)
    item.id=id
  }
  for(const s of part.sources)rename(s,"src")
  for(const s of part.sections){
    rename(s,"sec")
    for(const g of s.groups){
      rename(g,"grp")
      for(const q of g.questions){
        rename(q,"q")
        if(q.span)q.span.source_id=ids.get(q.span.source_id)??q.span.source_id
        for(const sub of q.subparts)rename(sub,"part")
      }
    }
  }
  for(const b of part.unparsed_blocks){
    b.span.source_id=ids.get(b.span.source_id)??b.span.source_id
    if(b.after_id)b.after_id=ids.get(b.after_id)??null
  }
  return {...base,sources:base.sources.concat(part.sources),sections:base.sections.concat(part.sections),
    unparsed_blocks:base.unparsed_blocks.concat(part.unparsed_blocks)}
}

function remembered(key:string, fallback=""){
  try{return sessionStorage.getItem("paper."+key)??fallback}catch{return fallback}
}
function remember(key:string,v:string){
  try{sessionStorage.setItem("paper."+key,v)}catch{/* keep in memory */}
}
export function Start(p:Props){
  const [paste,setPaste]=useState(p.initial==="paste")
  const wishKey=p.current?"extra":"wish"
  const [text,setText]=useState(()=>remembered(wishKey))
  const [raw,setRaw]=useState(()=>remembered("raw"))
  const [scene,setScene]=useState<keyof typeof scenes>()
  const [ref,setRef]=useState("")
  const [guide,setGuide]=useState(false)
  const [choices,setChoices]=useState(["","",""])
  const [topic,setTopic]=useState("")
  const [subject,setSubject]=useState(p.initial==="home"?"":p.subject)
  const [model,setModel]=useState("")
  const [busy,setBusy]=useState("")
  const [error,setError]=useState("")
  const [assistant,setAssistant]=useState("")
  const [copied,setCopied]=useState(false)
  const [pending,setPending]=useState<ParseResponse>()
  const lock=useRef(false)
  const area=useRef<HTMLTextAreaElement>(null)
  const inferred=SUBJECT_OPTIONS.find(o=>(text+" "+topic).includes(o.label))?.value
  const kind=subject||inferred||"general"
  const wish=[subject?getSubjectLabel(subject):"",...choices,topic,scene,text].filter(Boolean).join("，")
  const prompt=[
    "根据教师要求原创试题。老师明确指定的范围、题型、题量、难度和总分优先，未指定的部分根据学生情况和时间合理安排。给出可直接作答的完整材料，逐题独立检查答案和干扰项。",
    "教师要求："+wish,
    scene?instructions[scene]:"",
    scene==="错题变式"&&ref?"参考题（只参考考点，换情境重新命题）："+ref:"",
    ...getSubjectQualityRules(kind),
    "只输出以下纯文本结构，不用代码框、前言、后记或分隔线。尖括号内容替换为实际内容。每个字段另起一行。",
    "标题：<简短卷名>","大题：<名称> | <题型代码> | <每题分值数字>","说明：<作答要求>",
    "1. <题干>","A. <选项>","B. <选项>","C. <选项>","D. <选项>","答案：<正确选项字母或答案>","解析：<简明依据>",
    "题干、对话或解析如需换行，每个续行必须以两个半角空格开头。重复小题和大题至满足要求。全卷小题连续编号。题型代码选 choice、fill、solution、calculation、short_answer、reading、cloze、grammar、writing。非选择题省略选项。共享语篇用单独一行 材料： 开始，正文后另起一行 材料结束 ，随后列各小题，最后另起一行 组结束 。数学公式用 $...$。"
  ].filter(Boolean).join("\n")
  useEffect(()=>{
    if(!p.offline)fetch("/api/ai/status").then(r=>r.json()).then(x=>setModel(x.model||"")).catch(()=>setModel(""))
  },[p.offline])
  useEffect(()=>remember(wishKey,text),[text,wishKey])
  useEffect(()=>remember("raw",raw),[raw])
  function working(msg:string){lock.current=!!msg; setBusy(msg);p.working(!!msg)}
  async function organize(value:string,subj=kind,truncated=false){
    setRaw(value);remember("raw",value);setPaste(true);setError("");setPending(undefined)
    working("正在整理试题…")
    try{
      const opts={subject_id:subj,entry:"paste" as const,...p.profile}
      const result=await parseDraft(value,opts,p.offline)
      if(!result.summary.question_count)throw Error("还没找到题号。请保留原文，检查每道题是否以 1. 这样的编号开头。")
      const sample=value===SAMPLE_MATH||value===SAMPLE_ENGLISH
      if(!sample&&choices[0])result.draft.meta.grade=choices[0]
      if(!sample&&choices[2])result.draft.meta.minutes=parseInt(choices[2])
      if(p.current||truncated||result.summary.unparsed_count){
        setPending(result)
        if(truncated)setError("回答达到长度上限，可能没有出完。请检查原文。")
      }else {setRaw("");remember("raw","");p.done(result,"new")}
    }catch(e){setError(e instanceof Error?e.message:"暂时无法整理，请检查原文。")}
    finally{working("")}
  }
  async function generate(content:string){
    if(lock.current)return
    working("正在出题，请稍候…");setError("")
    try{
      const response=await fetch("/api/ai/generate",{method:"POST",headers:{"Content-Type":"application/json","X-Paper-Action":"generate"},body:JSON.stringify({prompt:content})})
      const data=await response.json()
      if(!response.ok)throw Error(data.detail)
      await organize(data.text,kind,data.truncated)
    }catch(e){working("");setError(e instanceof Error?e.message:"未收到试题，已保留要求。")}
  }
  async function copy(){
    try{await navigator.clipboard.writeText(assistant);setCopied(true)}
    catch{setError("请展开提示词，选中后复制。")}
  }
  const allowed=!!(text.trim()||topic.trim()||(scene==="错题变式"&&ref.trim()))
  const select=<select aria-label="出题学科" value={subject} onChange={e=>{setSubject(e.target.value);setPending(undefined)}}>
    <option value="">{inferred?getSubjectLabel(inferred):"学科可选"}</option>
    {SUBJECT_OPTIONS.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
  return <main className="stationery">
    <div className="desk">
      {p.current&&<button className="inkLink" disabled={!!busy} onClick={p.back}>‹ 返回试卷</button>}
      <h1>{paste?"把试题粘贴到这里":assistant?"出题要求已写好":p.current?"还想补充什么题？":"今天想出点什么题？"}</h1>
      <p className="intro">{paste?"粘贴后自动整理，原文会一起保留。":assistant?"复制给常用的 AI，再把回答贴回来。":"说说学生哪里容易错，或者告诉我这节课刚讲了什么。"}</p>
      {p.resume&&<button disabled={!!busy} className="resume" onClick={p.resume}>恢复刷新前的未保存试卷 →</button>}
      <fieldset disabled={!!busy}>
      {!paste&&!assistant?<><div className="pad">
        <textarea ref={area} aria-label="出题要求" value={text} onChange={e=>setText(e.target.value)}
          placeholder={scene?scenes[scene]:"比如，初二英语，现在完成时和一般过去时总是分不清，来份 15 分钟的小练习。"} />
        <div className="tools">
          {select}
          <button onClick={()=>setGuide(!guide)} aria-expanded={guide}>{guide?"收起引导":"帮我选一选"}</button>
          {model&&<button onClick={()=>{if(allowed)setAssistant(prompt);else {setGuide(true);area.current?.focus()}}}>用其他 AI</button>}
          <button className="stamp" onClick={()=>{if(!allowed){setGuide(true);area.current?.focus();return}
            if(model)void generate(prompt);else setAssistant(prompt)}}>{busy|| (model?"直接出题 →":"生成提示词 →")}</button>
        </div>
      </div>
      <div className="sceneRow">{(Object.keys(scenes) as (keyof typeof scenes)[]).map(s=>
        <button key={s} aria-pressed={s===scene} onClick={()=>{setScene(s===scene?undefined:s);area.current?.focus()}}>{s}</button>)}</div>
      {(scene==="错题变式")&&<textarea className="source" placeholder="粘贴原题，先去掉学生姓名" value={ref} onChange={e=>setRef(e.target.value)}/>}
      {guide&&<div className="guide">
        <input placeholder="想练什么？例如，三角形全等" value={topic} onChange={e=>setTopic(e.target.value)}/>
        {guides.map((g,i)=><div key={i}>{g.split(" ").map(v=><button key={v} aria-pressed={choices[i]===v} onClick={()=>setChoices(choices.map((c,j)=>i===j?(c===v?"":v):c))}>{v}</button>)}</div>)}
        <p>{wish||"只选需要的内容，其他交给 AI。"}</p>
      </div>}
      <div className="fine">{model?model+" · 直接出题会发送本次要求和参考题，按模型用量计费。":"本机 AI 未连接，可以免费整理提示词交给常用 AI。"}</div>
      <div className="shortcuts">
        <button onClick={()=>{setPaste(true);setError("")}}>粘贴已有试题</button>
        <PromptDialog subjectId={kind} grade={choices[0]} onPaste={()=>setPaste(true)} onUse={(s,id)=>{setSubject(id);setAssistant(s)}}/>
        {!p.current&&<button onClick={()=>p.blank(kind)}>手动建卷</button>}
      </div></>:assistant&&!paste?<div className="guide">
        <textarea aria-label="完整提示词" className="source" value={assistant} onChange={e=>{setAssistant(e.target.value);setCopied(false)}}/>
        <button onClick={()=>{setAssistant("");setCopied(false)}}>返回修改</button>
        <button onClick={copy}>{copied?"已复制":"复制提示词"}</button>
        <button onClick={()=>setPaste(true)}>粘贴回答</button>
        {model&&<button className="stamp" onClick={()=>generate(assistant)}>直接出题 · 计费</button>}
      </div>:<>
        <div className="pad">
          <textarea onFocus={e=>e.target.select()} aria-label="试题原文" value={raw} placeholder="在此粘贴完整试题…" onChange={e=>{setRaw(e.target.value);setPending(undefined)}}
            onPaste={e=>{const value=e.clipboardData.getData("text");if(!value||lock.current)return
              const t=e.currentTarget
              if(t.value&&t.selectionEnd-t.selectionStart!==t.value.length)return
              e.preventDefault();void organize(value)}}/>
          <div className="tools"><button onClick={()=>{setPaste(false);setPending(undefined);setError("")}}>‹ 返回</button>{select}
          <button onClick={()=>{setRaw("");setPending(undefined);setError("")}}>清空</button>
          <button className="stamp" disabled={!raw.trim()} onClick={()=>organize(raw)}>整理试题</button></div>
        </div>
        {pending&&<div className="guide">
          <p>已整理 {pending.summary.question_count} 题{pending.summary.unparsed_count?"，有 "+pending.summary.unparsed_count+" 处需要检查":""}</p>
          {pending.draft.unparsed_blocks.map((b,i)=><p key={i}>{b.raw}</p>)}
          {p.current&&<button className="stamp" onClick={()=>p.done(pending,"append")}>作为新大题追加</button>}
          <button onClick={()=>p.done(pending,"new")}>新建独立试卷</button>
          {p.current&&<button onClick={()=>{if(confirm("替换整卷会移除当前所有题目，确认替换？"))p.done(pending,"replace")}}>替换整卷</button>}
        </div>}
        <div className="shortcuts"><button onClick={()=>{if(!raw||confirm("用数学示例替换输入框中的原文？"))void organize(SAMPLE_MATH,"math")}}>数学示例</button>
        <button onClick={()=>{if(!raw||confirm("用英语示例替换输入框中的原文？"))void organize(SAMPLE_ENGLISH,"english")}}>英语示例</button>
        <details><summary>格式说明</summary>标题：卷名<br/>大题：选择题 | choice | 2<br/>1. 题干<br/>A. 选项（每项一行）<br/>答案：A<br/>解析：依据</details></div>
      </>}
      </fieldset>
      <div role="status">{busy||error}</div>
      {!p.current&&!paste&&!assistant&&p.recent.length>0&&<section className="recent"><h2>最近编辑</h2>
        {p.recent.slice(0,3).map(r=><button disabled={!!busy} key={r.id} onClick={()=>p.open(r.id)}><span>{r.title}</span><small>{getSubjectLabel(r.subject_id)} · {r.updated_at.slice(0,10)}</small></button>)}</section>}
    </div>
  </main>
}
