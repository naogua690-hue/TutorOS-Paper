import { PaperSheet } from "./Preview"
import { useEffect, useRef, useState } from "react"
import type { PaperDocument, PaperListItem, PrintProfile, ParseResponse } from "../../../contracts/types"
import { parseDraft } from "./PasteImport"
import {usePages} from "./capture"
import { formatDraftTime, formatTokenUsage, gradeForStage, humanizeProtocolLine, typedConditions } from "../../../packages/paper-core/src/paperDisplay"
import {useConnection} from "./Connection"
import {RegionSpecDialog,type RegionSpecItem} from "./RegionSpecDialog"
import {RegionPicker} from "./RegionPicker"
import { teachingModes, teachingBrief, externalPrompt, directPrompt, inferSubjectFromText, mergeFollowupRequirement, promptRequirement, supplementContext, regionSpecContextLine } from "../../../packages/paper-core/src/prompt"
import { describeReviewIssues, importHint, removeBlockIssue } from "../../../packages/paper-core/src/importHints"
import { computeNumbering } from "../../../packages/paper-core/src/numbering"
import { PromptReview, type PromptDraft } from "./PromptReview"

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
const gradeStages: { key: "primary" | "junior" | "senior"; label: string; grades: string[] }[] = [
  { key: "primary", label: "小学", grades: ["一年级", "二年级", "三年级", "四年级", "五年级", "六年级"] },
  { key: "junior", label: "初中", grades: ["七年级", "八年级", "九年级"] },
  { key: "senior", label: "高中", grades: ["高一", "高二", "高三"] },
]
const otherChipGroups = [
  { idx: 1, label: "学情", values: ["刚刚学完", "基础薄弱", "经常出错", "正常巩固", "想拔高"] },
  { idx: 2, label: "时长", values: ["5分钟", "10分钟", "20分钟", "40分钟"] },
]
type Props={
  paper?:PaperDocument; variant:string;current:boolean; offline:boolean; recent:PaperListItem[]; profile:PrintProfile
  initial:"home"|"paste"|"add"; subject:string
  resume?:()=>void; open:(id:string)=>void; blank:(subject:string)=>void; back:()=>void
  done:(result:ParseResponse,mode:string,usageNote?:string,mergeMatchingSections?:boolean)=>void; working:(busy:boolean)=>void
}
function remembered(key:string, fallback=""){
  try{return sessionStorage.getItem("paper."+key)??fallback}catch{return fallback}
}
function remember(key:string,v:string){
  try{sessionStorage.setItem("paper."+key,v)}catch{/* keep in memory */}
}
export function Start(p:Props){
  const [generated,setGenerated]=useState(false)
  const [paste,setPaste]=useState(p.initial==="paste")
  const wishKey=p.current?"extra":"wish"
  const [text,setText]=useState(()=>p.variant?"":remembered(wishKey))
  const [raw,setRaw]=useState(()=>remembered("raw"))
  const [scene,setScene]=useState<keyof typeof scenes|undefined>(p.variant?"错题变式":undefined)
  const [ref,setRef]=useState(p.variant)
  const [chipsOpen,setChipsOpen]=useState(false)
  const [gradeStage,setGradeStage]=useState<"primary"|"junior"|"senior">("junior")
  const [choices,setChoices]=useState(["","",""])
  const [subject,setSubject]=useState(p.initial==="home"?"":p.subject)
  const {model,panel}=useConnection(p.offline)
  const [busy,setBusy]=useState("")
  const [error,setError]=useState("")
  const draftKey="prompt."+(p.variant?"variant.":"")+(p.current?p.paper?.meta.id||"extra":"home")
  const [drafts,setDrafts]=useState<PromptDraft[]>(()=>{
    try{
      const list=JSON.parse(remembered(draftKey,"[]"))
      return Array.isArray(list)?list.filter(d=>d&&typeof d.full==="string"&&typeof d.original==="string"&&typeof d.subject==="string"):[]
    }catch{return []}
  })
  const [reviewing,setReviewing]=useState(false)
  const assistant=reviewing?drafts[0]:undefined
  function storeDrafts(next:PromptDraft[]){
    setDrafts(next)
    try{sessionStorage.setItem("paper."+draftKey,JSON.stringify(next))}
    catch{setError("浏览器未能保存手改稿，刷新前请复制全文。")}
  }
  function openDraft(index:number){
    const selected=drafts[index]
    setError("")
    storeDrafts([selected,...drafts.filter(d=>d!==selected)])
    setReviewing(true)
  }
  const [pending,setPending]=useState<ParseResponse>()
  const [reviewHighlightId,setReviewHighlightId]=useState<string|null>(null)
  const [appendSeparate,setAppendSeparate]=useState(false)
  const [usageNote,setUsageNote]=useState("")
  const lock=useRef(false)
  const area=useRef<HTMLTextAreaElement>(null)
  const originalQuestion=useRef<HTMLTextAreaElement>(null)
  const reviewSourceRef=useRef<HTMLDetailsElement>(null)
  const rawInputRef=useRef<HTMLTextAreaElement>(null)
  const reviewSheetRef=useRef<HTMLElement>(null)
  const stationeryRef=useRef<HTMLElement>(null)
  const replyInputRef=useRef<HTMLInputElement>(null)
  const [region,setRegion]=useState(()=>remembered("region"))
  const [edition,setEdition]=useState(()=>remembered("edition."+(subject||inferSubjectFromText(text)||"general")))
  const [matchedSpec,setMatchedSpec]=useState<RegionSpecItem|null>(null)
  const [unmatchedGradeCount,setUnmatchedGradeCount]=useState(0)
  const [specDialogOpen,setSpecDialogOpen]=useState(false)
  const [specTick,setSpecTick]=useState(0)
  const lastKind=useRef(subject||inferSubjectFromText(text)||"general")
  const [unit,setUnit]=useState("")

  const [stageNote,setStageNote]=useState("")
  const [ignoredSpec,setIgnoredSpec]=useState("")
  const [specKey,setSpecKey]=useState("")
  const [followup,setFollowup]=useState("")
  const [question,setQuestion]=useState("")
  const [reply,setReply]=useState("")
  const mergedRequirement=[text.trim(),followup.trim()].filter(Boolean).join("\n")
  const inferred=inferSubjectFromText(mergedRequirement)
  const kind=subject||inferred||"general"
  useEffect(()=>{
    stationeryRef.current?.scrollTo({top:0,behavior:"auto"})
    if(question&&!paste)replyInputRef.current?.focus({preventScroll:true})
  },[question,paste])
  useEffect(()=>{
    if(p.current)stationeryRef.current?.scrollTo({top:0,behavior:"auto"})
  },[p.current,p.initial])
  useEffect(()=>remember("region",region),[region])
  const typed=typedConditions(text)
  const selectedGrade=choices[0]||typed.grade
  const duration=choices[2]||typed.duration
  const matchKey=JSON.stringify([region,kind,selectedGrade,specTick])
  const activeSpec=specKey===matchKey && matchedSpec?.id!==ignoredSpec ? matchedSpec : null
  useEffect(()=>{
    if(p.offline||!region.trim()||kind==="general"){setMatchedSpec(null);setUnmatchedGradeCount(0);return}
    let cancelled=false
    const params=new URLSearchParams({region:region.trim(),subject_id:kind})
    if(selectedGrade)params.set("grade",selectedGrade)
    const timer=window.setTimeout(()=>{
      fetch(`/api/region-specs?${params.toString()}`,{cache:"no-store"})
        .then(r=>r.ok?r.json():null)
        .then(data=>{
          if(cancelled)return
          setSpecKey(matchKey)
          setMatchedSpec(data?.matched??null)
          setUnmatchedGradeCount(Number(data?.unmatched_grade_count||0))
        })
        .catch(()=>{if(!cancelled){setMatchedSpec(null);setUnmatchedGradeCount(0)}})
    },180)
    return ()=>{cancelled=true;window.clearTimeout(timer)}
  },[p.offline,region,kind,selectedGrade,specTick])
  useEffect(()=>{
    if(lastKind.current===kind)return
    const carried=lastKind.current==="general"?edition:""
    const next=remembered("edition."+kind,carried)
    if(carried)remember("edition."+kind,next)
    lastKind.current=kind
    setEdition(next)
  },[kind,edition])
  const pages=usePages(p.offline,!paste&&!assistant&&!busy)
  const regionNote=regionSpecContextLine(region,edition,activeSpec?.spec_text||"","已套用地区模板")
  function buildContext(activeKind:string){
    const activeSubjectContext=activeKind!=="general"?"学科："+getSubjectLabel(activeKind):""
    return [
      activeSubjectContext,
      region.trim()?"地区："+region.trim():"",
      edition.trim()?"教材："+edition.trim():"",
      unit.trim()?"单元或考点："+unit.trim():"",
      ...choices,scene?scene+"："+teachingModes[scene].goal:"",
      regionNote, p.paper&&!p.variant?supplementContext(p.paper):"",
    ].filter(Boolean)
  }
  const subjectContext=kind!=="general"?"学科："+getSubjectLabel(kind):""
  const context=buildContext(kind)
  const source=[scene==="错题变式"?ref:"",pages.source].filter(Boolean).join("\n")
  const brief=teachingBrief(mergedRequirement,context,source)
  const prompt=externalPrompt(brief)

  useEffect(()=>{if(!p.variant)remember(wishKey,text)},[text,wishKey,p.variant])
  useEffect(()=>remember("raw",raw),[raw])
  function working(msg:string){lock.current=!!msg; setBusy(msg);p.working(!!msg)}
  async function organize(value:string,subj=kind,truncated=false,warning="",minutes?:number,tokenNote=""){
    setRaw(value);remember("raw",value);setPaste(true);setError("");setPending(undefined);setReviewHighlightId(null);setUsageNote(tokenNote)
    working("正在整理试题…")
    try{
      const opts={subject_id:subj,entry:"paste" as const,...p.profile}
      const result=await parseDraft(value,opts,p.offline)
      if(!result.summary.question_count)throw Error("还没找到题号。请保留原文，检查每道题是否以 1. 这样的编号开头。")
      const sample=value===SAMPLE_MATH||value===SAMPLE_ENGLISH
      if(!sample){
        const grade=assistant ? assistant.grade : paste ? choices[0] : selectedGrade
        const time=assistant ? assistant.duration : paste ? choices[2] : duration
        if(grade)result.draft.meta.grade=grade
        const parsedTime=time?parseInt(time.replace(/\D+/g,""),10):NaN
        if(Number.isFinite(parsedTime)&&parsedTime>0)result.draft.meta.minutes=parsedTime
        else if(minutes)result.draft.meta.minutes=minutes
      }
      if(p.current||warning||truncated||result.summary.unparsed_count){
        setPending(result)
        if(warning)setError(warning)
        else if(truncated)setError("回答可能不完整，请对照原文检查。")
      }else {setRaw("");remember("raw","");setUsageNote("");p.done(result,"new",tokenNote)}
    }catch(e){setError(e instanceof Error?e.message:"暂时无法整理，请检查原文。")}
    finally{working("")}
  }
  async function generate(content:string,subjectId=assistant?.subject??kind){
    if(lock.current)return
    working("正在出题，请稍候…");setError("");setUsageNote("")
    try{
      const isSupplement = Boolean(p.paper && !p.variant);
      const response=await fetch("/api/ai/generate",{
        signal:AbortSignal.timeout(300_000),method:"POST",
        headers:{"Content-Type":"application/json","X-Paper-Action":"generate"},
        body:JSON.stringify({
          prompt:content,
          subject_id:subjectId,
          ...(isSupplement?{limits:{truncate_count:true},raw_requirement:text.trim()}:{}),
        })
      })
      const data=await response.json()
      if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:"暂时无法出题，要求已保留，请稍后再试。")
      if(data.clarify){setReply("");setQuestion(data.clarify);working("");return}
      if(typeof data.text!=="string"||!data.text.trim())throw Error("未收到试题，已保留要求。")
      setQuestion("")
      setGenerated(true)
      const tokenNote=formatTokenUsage(data)
      await organize(data.text,subjectId,data.truncated||data.needs_review,data.warning,data.minutes,tokenNote)
    }catch(e){
      working("")
      setError(e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError || e instanceof DOMException)
        ? e.message : "未收到试题，已保留要求。请先确认本次是否出题成功，再决定是否重试。")
    }
  }
  const allowed=!!(text.trim()||unit.trim()||source.trim())
  const review=!pages.ready||!!question
  const selectedChipSummary=choices.filter(Boolean).join(" · ")
  const conflict=Boolean((typed.grade&&choices[0]&&typed.grade!==choices[0])||(typed.duration&&choices[2]&&typed.duration!==choices[2]))
  function showPrompt(full=prompt,id=kind,summary=[getSubjectLabel(id),selectedGrade,choices[1],duration,unit,scene,text.match(/\d+\s*[道题]/)?.[0]].filter(Boolean).join(" · ")){
    const saved=drafts[0]
    if(saved && saved.original===full && saved.subject===id){openDraft(0);return}
    if(saved && saved.full!==saved.original && !confirm("将保留手改稿，可从首页恢复。现在生成新稿？")){
      openDraft(0);return
    }
    setError("")
    storeDrafts([{full,original:full,subject:id,summary,grade:selectedGrade,duration},...drafts.filter(d=>d.full!==d.original).slice(0,4)])
    setReviewing(true)
  }
  function start(direct:boolean){
    if(scene==="错题变式"&&!source.trim()){setError("请先粘贴原题，或放入原题截图。");originalQuestion.current?.focus();return}
    if(conflict){area.current?.focus();return}
    if(!allowed){setError("再写一个考点，例如一般过去时。");area.current?.focus();return}
    if(!direct){showPrompt();return}
    const saved=drafts[0]
    if(saved && saved.full!==saved.original){
      if(saved.original===prompt){openDraft(0);void generate(directPrompt(saved.full));return}
      if(!confirm("本次只发送当前要求，手改提示词仍保留在本机。继续出题？"))return
    }
    void generate(directPrompt(brief))
  }
  function submitReply(){
    if(!reply.trim()||lock.current)return
    const addition="老师补充："+reply.trim()
    setReply("");setQuestion("")
    if(assistant){
      const baseReq=promptRequirement(assistant.full).value
      const nextSubject=assistant.subject!=="general"
        ? assistant.subject
        : (inferSubjectFromText([baseReq,addition].filter(Boolean).join("\n"))||"general")
      const nextFull=mergeFollowupRequirement(assistant.full,addition,nextSubject)
      storeDrafts([{...assistant,full:nextFull,subject:nextSubject},...drafts.slice(1)])
      void generate(directPrompt(nextFull),nextSubject)
      return
    }
    const nextFollowup=[followup,addition].filter(Boolean).join("\n")
    const nextRequirement=[text.trim(),nextFollowup].filter(Boolean).join("\n")
    const nextKind=subject||inferSubjectFromText(nextRequirement)||"general"
    const nextBrief=teachingBrief(nextRequirement,buildContext(nextKind),source)
    setFollowup(nextFollowup)
    void generate(directPrompt(nextBrief),nextKind)
  }
  const disclosure="将发送要求、所选条件和参考材料"+(p.paper&&!p.variant?"、原卷摘要（含材料和题干节选）":"")+"给已连接的 AI。"
  const total=pending?computeNumbering(pending.draft).totalScore:0
  const reviewIssues=pending?describeReviewIssues(pending.draft,pending.checks.issues):[]
  function focusReviewSource(){
    if(reviewSourceRef.current)reviewSourceRef.current.open=true
    window.requestAnimationFrame(()=>{
      reviewSourceRef.current?.scrollIntoView({behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest"})
      rawInputRef.current?.focus({preventScroll:true})
    })
  }
  function locateReviewTarget(targetId:string){
    setReviewHighlightId(targetId)
    window.requestAnimationFrame(()=>{
      const container=reviewSheetRef.current
      if(!container)return
      const escaped=typeof CSS!=="undefined"&&typeof CSS.escape==="function"
        ? CSS.escape(targetId)
        : targetId.replace(/["\\]/g,"\\$&")
      const node=container.querySelector(`[data-entity-id="${escaped}"]`)
      node?.scrollIntoView({behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"center"})
    })
  }
  function adopt(index:number){
    if(!pending)return
    const hint=importHint(pending.draft,index)
    if(!hint)return
    const draft=hint.apply()
    const issues=removeBlockIssue(pending.checks.issues,index,pending.draft,draft)
    setPending({...pending,draft,summary:{...pending.summary,unparsed_count:draft.unparsed_blocks.length},
      checks:{...pending.checks,issues,warning_count:issues.filter(i=>i.level==="warning").length}})
    setReviewHighlightId(null)
  }
  const focus=<div className="focusFields">
    <div className="fieldBox"><span className="fieldTitle">地区</span><RegionPicker value={region} onChange={setRegion} placeholder="选择或输入省市"/></div>
    <label>教材版本<input aria-label="教材版本" value={edition} placeholder="版本与册次" onChange={e=>{remember("edition."+kind,e.target.value);setEdition(e.target.value)}}/></label>
    <label>单元或考点<input aria-label="单元或考点" value={unit} placeholder="单元标题或知识点" onChange={e=>setUnit(e.target.value)}/></label>
  </div>
  const select=<select aria-label="出题学科" value={subject} onChange={e=>{setSubject(e.target.value);setUnit("");setPending(undefined)}}>
    <option value="">{inferred?getSubjectLabel(inferred):"学科可选"}</option>
    {SUBJECT_OPTIONS.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
  return <main ref={stationeryRef} className="stationery">
    <div className="desk">
      {p.current&&<button className="inkLink" disabled={!!busy} onClick={p.back}>‹ 返回试卷</button>}
      <h1>{pending?"核对试题":paste?(generated?"核对本次出题":assistant?"粘贴 AI 生成的试题":"粘贴已有试题"):assistant?"出题要求已写好":p.current?"还想补充什么题？":"今天想出点什么题？"}</h1>
      <p className="intro">{pending?"请核对题目、分值和答案。":paste?(generated?"已保留 AI 原稿，可以修改后重新整理，也可以先放入试卷。":"粘贴带题号的试题原文，自动识别并排成试卷。无需调用 AI。"):assistant?"把提示词复制给常用的 AI，拿到试题后回来导入。":"写下年级、想练的内容和时长，有现成试题也可以直接粘贴。"}</p>
      {p.resume&&<button disabled={!!busy} className="resume" onClick={p.resume}>恢复刷新前的未保存试卷 →</button>}
      <fieldset disabled={!!busy}>
      {question&&!paste&&<form className="clarify" onSubmit={e=>{e.preventDefault();submitReply()}}>
        <label>{question}<input ref={replyInputRef} aria-label="补充范围" value={reply} onChange={e=>setReply(e.target.value)} placeholder="写下补充要求，按回车提交"/></label>
        <button type="button" onClick={()=>{setQuestion("");setReply("")}}>取消</button>
        <button type="submit" className="stamp" disabled={!reply.trim()}>提交补充并出题</button>
        <div className="fine">按量计费 · {disclosure}</div>
      </form>}
      {!paste&&!assistant?<>
      <div className="startLinks">
        {drafts.map((d,i)=><button key={i} title={d.summary} onClick={()=>openDraft(i)}>{i?"恢复旧稿 "+i:"继续编辑提示词"}</button>)}
      </div>
      {pages.picker}
      <div className="pad" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!busy)pages.add(e.dataTransfer.files)}}>
        <div className="contextRow"><label>学科{select}</label>
          <details className="bookRegion">
            <summary>教材与地区{[region,edition,unit,activeSpec && "已套用 "+activeSpec.name].filter(Boolean).map((item,i)=><span key={i}> · {item}</span>)}</summary>
            {focus}
            <div className="regionStatusRow">
              <button type="button" className="regionLink" onClick={()=>setSpecDialogOpen(true)}>地区模板</button>
              {specKey===matchKey && matchedSpec
                ? activeSpec
                  ? <button type="button" className="regionTag" onClick={()=>setIgnoredSpec(activeSpec.id)}>已套用：{activeSpec.name} · 取消套用</button>
                  : <button type="button" className="regionLink" onClick={()=>setIgnoredSpec("")}>套用：{matchedSpec.name}</button>
                : specKey===matchKey && unmatchedGradeCount>0 && <small>选择年级后可自动匹配地区模板</small>}
            </div>
          </details>
        </div>
        <textarea ref={area} aria-label="出题要求" value={text} onChange={e=>{setText(e.target.value);setError("")}}
          placeholder={scene?scenes[scene]:"比如，初二英语，现在完成时和一般过去时总是分不清，来份 15 分钟的小练习。"} />
        {(error||busy||conflict)&&<div className="entryFeedback" role="status">{busy||error||"文字和快捷选项不一致，请修改要求或取消冲突的年级、时长。"}</div>}
        <div className="entryPaths">
          <div><button className={model ? "" : "stamp"} disabled={review} onClick={()=>start(false)}>免费生成提示词</button>
            <small>复制给常用的 AI</small></div>
          <div><button className={model ? "stamp" : ""} disabled={review||!model} onClick={()=>start(true)}>直接 AI 出题</button>
            <small>{model?"按用量计费":"连接 AI 后可用"}</small></div>
          <div><button onClick={()=>{setPaste(true);setError("")}}>粘贴已有试题</button>
            <small>自动整理成卷</small></div>
        </div>
        <div className="padChipsWrap">
          <div className="padChipsHead">
            <button type="button" className="chipToggle" aria-expanded={chipsOpen} onClick={()=>setChipsOpen(!chipsOpen)}>
              {chipsOpen?"收起快捷选项 ▴":`快捷选项${selectedChipSummary?"："+selectedChipSummary:""} ▾`}
            </button>
          </div>
          {chipsOpen&&<div className="padChips">
            <div className="chipRow" role="group" aria-label="年级">
              <span className="chipLabel">年级</span>
              <div className="chipItems">
                <span className="stageTabs" role="tablist" aria-label="学段">
                  {gradeStages.map(st=><button type="button" key={st.key} role="tab" aria-selected={gradeStage===st.key}
                    className={`stageTab${gradeStage===st.key?" is-active":""}`}
                    onClick={()=>{
                      const next=gradeForStage(choices[0],st.grades)
                      setStageNote(next!==choices[0]?"已取消"+choices[0]+"，可重新选择年级。":"")
                      setError("")
                      setGradeStage(st.key)
                      setChoices([next,choices[1],choices[2]])
                    }}>{st.label}</button>)}
                </span>
                {(gradeStages.find(st=>st.key===gradeStage)?.grades??[]).map(v=><button type="button" key={v} className="quickChip" aria-pressed={choices[0]===v}
                  onClick={()=>{setStageNote("");setError("");setChoices(prev=>[prev[0]===v?"":v,prev[1],prev[2]])}}>{v}</button>)}
              </div>
            </div>
            {stageNote&&<small role="status">{stageNote}</small>}
            {otherChipGroups.map(g=><div key={g.label} className="chipRow" role="group" aria-label={g.label}>
              <span className="chipLabel">{g.label}</span>
              <div className="chipItems">
                {g.values.map(v=><button type="button" key={v} className="quickChip" aria-pressed={choices[g.idx]===v}
                  onClick={()=>{setError("");setChoices(prev=>prev.map((c,j)=>g.idx===j?(c===v?"":v):c))}}>{v}</button>)}
              </div>
            </div>)}
          </div>}
        </div>
        {(scene==="错题变式")&&<textarea ref={originalQuestion} className="source" aria-label="参考原题" placeholder="粘贴原题文字或截图。先去掉姓名，补全图形条件。" value={ref} onChange={e=>{setRef(e.target.value);setError("")}}/>}
        <div className="tools">
          <button className="attach" title="可粘贴、拖入或选择 PDF 截图" onClick={pages.choose}>
            <svg aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M21 11 12 20a6 6 0 0 1-8-9L13 2a4 4 0 0 1 6 6L10 17a2 2 0 0 1-3-3l9-9"/></svg>放入截图</button>
        </div>
      </div>
      {pages.panel}
      {panel}
      <div className="sceneRow">{(Object.keys(scenes) as (keyof typeof scenes)[]).map(s=>
        <button key={s} aria-pressed={s===scene} onClick={()=>{setScene(s===scene?undefined:s);area.current?.focus()}}>{s}</button>)}</div>
      {scene&&<p className="modeHint">{teachingModes[scene].hint}</p>}
      <div className="shortcuts">
        <PromptDialog conflict={conflict} pages={pages} context={[...context.filter(value=>value!==subjectContext&&value!==choices[0]),mergedRequirement,scene==="错题变式"?ref:""].filter(Boolean).join("\n")} subjectId={kind} grade={selectedGrade} onPaste={()=>setPaste(true)} onUse={(s,id,summary)=>showPrompt(s,id,[getSubjectLabel(id),summary].filter(Boolean).join(" · "))}/>
      </div>
      <RegionSpecDialog open={specDialogOpen} offline={p.offline} defaultRegion={region} defaultSubjectId={kind} defaultGrade={selectedGrade}
        onClose={()=>setSpecDialogOpen(false)} onChanged={()=>setSpecTick(t=>t+1)}/></>:assistant&&!paste?<div className="guide">
        <PromptReview draft={assistant} change={d=>storeDrafts([d,...drafts.slice(1)])}
          paste={()=>{setSubject(assistant.subject);setPaste(true)}} back={()=>{setReviewing(false);setError("")}}/>
        {model&&<><button disabled={review||!assistant.full.trim()} onClick={()=>generate(directPrompt(assistant.full))}>直接出题 · 按量计费</button>
          <p className="fine">{disclosure}</p></>}
        {panel}
      </div>:<>
        {pending&&!p.current&&<button onClick={()=>{setGenerated(false);setPaste(false);setPending(undefined);setUsageNote("");setError("")}}>‹ 返回</button>}
        <details ref={reviewSourceRef} className="importSource" open={!pending}>
          <summary>查看或修改试题原文</summary>
          <div className="pad">
            <textarea ref={rawInputRef} onFocus={e=>e.target.select()} aria-label="试题原文" value={raw} placeholder="在此粘贴完整试题…" onChange={e=>{setRaw(e.target.value);setPending(undefined);setReviewHighlightId(null);setError("")}}
              onPaste={e=>{const value=e.clipboardData.getData("text");if(!value||lock.current)return
                const t=e.currentTarget
                if(t.value&&t.selectionEnd-t.selectionStart!==t.value.length)return
                e.preventDefault();void organize(value)}}/>
            <div className="tools">{!pending&&<button onClick={()=>{setGenerated(false);setPaste(false);setPending(undefined);setUsageNote("");setError("")}}>‹ 返回</button>}{select}
            <button onClick={()=>{setRaw("");setPending(undefined);setUsageNote("");setError("")}}>清空</button>
            <button className="stamp" disabled={!raw.trim()} onClick={()=>organize(raw)}>整理试题</button></div>
          </div>
        </details>
        {pending&&<div className="guide reviewCard">
          <div className="reviewAlerts" role="status">
            {error&&<p>{error}</p>}
            {pending.draft.unparsed_blocks.length>0&&<p>这些内容还没放进试卷，不会打印。请确认卷名和分值，或修改原文后重新整理。</p>}
            {pending.draft.unparsed_blocks.map((b,i)=>{
              const hint=importHint(pending.draft,i)
              return <div className="importLine" key={b.span.start}>
                <span>{humanizeProtocolLine(b.raw)}</span>
                {hint&&<button type="button" onClick={()=>adopt(i)}>{hint.label}</button>}
              </div>
            })}
            {reviewIssues.map(item=><div className={`importLine reviewIssueRow ${item.level==="error"?"is-error":""}`} key={item.key}>
              <span>{item.message}</span>
              {item.targetId&&<button type="button" onClick={()=>locateReviewTarget(item.targetId!)}>定位查看</button>}
            </div>)}
            {(error||pending.draft.unparsed_blocks.length>0)&&<div className="reviewSourceLinkRow">
              <button type="button" onClick={focusReviewSource}>查看或修改原文</button>
            </div>}
          </div>
          <div className="reviewHead">
            <strong>共 {pending.summary.question_count} 题 · {total} 分</strong>
            {usageNote&&<small className="tokenNote">{usageNote}</small>}
          </div>
          <div className="reviewActions">
            {p.current&&<>
              <button className="stamp" onClick={()=>p.done(pending,"append",usageNote,!appendSeparate)}>
                {appendSeparate?"作为独立新大题追加":"追加到同类大题"}
              </button>
              <label style={{display:"inline-flex",alignItems:"center",gap:"0.35rem",fontSize:"0.85em",cursor:"pointer"}}>
                <input type="checkbox" checked={appendSeparate} onChange={e=>setAppendSeparate(e.target.checked)}/>
                作为独立新大题追加
              </label>
            </>}
            <button className={p.current?"":"stamp"} onClick={()=>p.done(pending,"new",usageNote)}>{p.current?"新建独立试卷":"进入编辑"}</button>
          </div>
          {p.current&&<div className="replacePaper"><button onClick={()=>{if(confirm("替换整卷会移除当前所有题目，确认替换？"))p.done(pending,"replace",usageNote)}}>替换整卷</button></div>}
          <section ref={reviewSheetRef} className="reviewSheet" aria-label="试卷核对">
            <PaperSheet doc={pending.draft} audience="teacher" highlightedId={reviewHighlightId} />
          </section>
        </div>}
        <div className="shortcuts"><button onClick={()=>{if(!raw||confirm("用数学示例替换输入框中的原文？"))void organize(SAMPLE_MATH,"math")}}>数学示例</button>
        <button onClick={()=>{if(!raw||confirm("用英语示例替换输入框中的原文？"))void organize(SAMPLE_ENGLISH,"english")}}>英语示例</button>
        <details><summary>格式说明与示例</summary><textarea className="source" readOnly aria-label="格式示例" onFocus={e=>e.target.select()} value={"标题：英语小测\n大题：动词填空 | 填空题 | 2\n1. I ____ (go) home yesterday.\n答案：went\n解析：用一般过去时。"}/></details></div>
      </>}
      </fieldset>
      {!pending&&(paste||assistant)&&<div role="status">{busy||error}</div>}
      {!p.current&&!paste&&!assistant&&p.recent.length>0&&<section className="recent"><h2>最近编辑</h2>
        {p.recent.slice(0,3).map(r=><button disabled={!!busy} key={r.id} onClick={()=>p.open(r.id)}><span>{r.title}</span><small>{getSubjectLabel(r.subject_id)} · {formatDraftTime(r.updated_at)}</small></button>)}</section>}
    </div>
  </main>
}
