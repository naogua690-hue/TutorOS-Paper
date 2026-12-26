import { PaperSheet } from "./Preview"
import { useEffect, useRef, useState } from "react"
import type { PaperDocument, PaperListItem, PrintProfile, ParseResponse } from "../../../contracts/types"
import { parseDraft } from "./PasteImport"
import {usePages} from "./capture"
import { formatDraftTime, formatTokenUsage, gradeForStage, humanizeProtocolLine, typedConditions } from "../../../packages/paper-core/src/paperDisplay"
import {useConnection} from "./Connection"
import {RegionSpecDialog,type RegionSpecItem} from "./RegionSpecDialog"
import {RegionPicker} from "./RegionPicker"
import { teachingModes, inferSubjectFromText, mergeFollowupRequirement, promptRequirement, supplementContext, regionSpecContextLine } from "../../../packages/paper-core/src/prompt"
import {
  applySectionExclusions,
  BLUEPRINT_SOURCE_LABELS,
  buildAuthoringBundle,
  buildBatchRepairPrompt,
  buildRepairPrompt,
  fixUnnumberedWritingLocally,
  formatBlueprintChipLabel,
  RECONCILE_STATUS_LABELS,
  recommendRepairScope,
  reconcileDocument,
  resolveDefaultScope,
  resolveEducationStage,
  STAGE_LABELS,
  summarizePaperSpec,
  type AuthoringInput,
  type PaperSpec,
  type ReconcileIssue,
  type ScopeOverride,
} from "../../../packages/paper-core/src/authoring/index"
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
const FORBIDDEN_TOPIC_EXAMPLES: Record<string, string> = {
  math: "二次函数、相似三角形",
  english: "被动语态、定语从句",
  science: "欧姆定律、化学方程式",
  zj_science: "欧姆定律、化学方程式",
  chinese: "文言虚词、议论文",
  social: "工业革命、气候类型",
  zj_social: "工业革命、气候类型",
  physics: "欧姆定律、电功率",
  chemistry: "化学方程式、酸碱盐",
  biology: "遗传与变异、光合作用",
  history: "工业革命、近代史事件",
  geography: "气候类型、板块构造",
  politics: "宪法原则、基本经济制度",
  morality: "宪法原则、基本经济制度",
}
function forbiddenPlaceholderForSubject(subjectId: string): string {
  const examples = FORBIDDEN_TOPIC_EXAMPLES[subjectId]
  return examples
    ? `输入禁考词（如：${examples}），回车添加`
    : "输入禁考词（如：超纲知识点或题型），回车添加"
}
const AI_GENERATE_STAGES = [
  { key: "spec", short: "规格解析", label: "正在解析命题规格、学段范围与题型结构…" },
  { key: "draft", short: "命题作答", label: "正在生成题干、选项、参考答案与分值配置…" },
  { key: "verify", short: "质量校验", label: "正在核对唯一解、题号连续性与防泄答规则…" },
  { key: "pack", short: "整理成卷", label: "正在补齐解析与评分标准，即将整理成卷…" },
] as const;

function resolveAiProgressState(elapsedSec: number): {
  stageIndex: number;
  percent: number;
  detail: string;
  timerText: string;
} {
  let stageIndex = 0;
  let percent = 16;
  let detail: string = AI_GENERATE_STAGES[0].label;
  if (elapsedSec < 5) {
    stageIndex = 0;
    percent = 16 + elapsedSec * 3;
    detail = AI_GENERATE_STAGES[0].label;
  } else if (elapsedSec < 16) {
    stageIndex = 1;
    percent = 32 + Math.min(22, (elapsedSec - 5) * 2);
    detail = AI_GENERATE_STAGES[1].label;
  } else if (elapsedSec < 36) {
    stageIndex = 2;
    percent = 56 + Math.min(22, Math.floor((elapsedSec - 16) * 1.1));
    detail = AI_GENERATE_STAGES[2].label;
  } else {
    stageIndex = 3;
    percent = Math.min(95, 80 + Math.floor((elapsedSec - 36) * 0.45));
    detail =
      elapsedSec >= 70
        ? "长卷深度思考中，请耐心等待（要求已保留，请勿重复提交）…"
        : AI_GENERATE_STAGES[3].label;
  }
  const timerText =
    elapsedSec >= 60
      ? `已耗时 ${Math.floor(elapsedSec / 60)} 分 ${elapsedSec % 60} 秒`
      : `已耗时 ${elapsedSec} 秒`;
  return { stageIndex, percent, detail, timerText };
}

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
function readScopeOverride(storageKey:string):ScopeOverride{
  try{
    const raw=localStorage.getItem(storageKey)
    if(!raw)return {}
    const parsed=JSON.parse(raw)
    if(!parsed||typeof parsed!=="object")return {}
    const next:ScopeOverride={}
    if(Array.isArray(parsed.selectedUnits)){
      const cleaned=parsed.selectedUnits.map((u:unknown)=>String(u||"").trim()).filter(Boolean)
      if(cleaned.length>0)next.selectedUnits=cleaned
    }
    if(Array.isArray(parsed.extraForbiddenTopics)){
      const cleaned=parsed.extraForbiddenTopics.map((u:unknown)=>String(u||"").trim()).filter(Boolean)
      if(cleaned.length>0)next.extraForbiddenTopics=cleaned
    }
    if(typeof parsed.focusNote==="string"&&parsed.focusNote.trim()){
      next.focusNote=parsed.focusNote
    }
    return next
  }catch{return {}}
}
function extractUnitTopic(unitLabel:string):string{
  return unitLabel
    .replace(/^[（(]?第[一二三四五六七八九十\d]+[章单元课节]\s*/,"")
    .replace(/^Unit\s*\d+\s*[:：\-]?\s*/i,"")
    .replace(/[（(][^()（）]*[）)]/g,"")
    .trim()
}
function extractUnitMatchTokens(unitLabel:string):string[]{
  const tokens=new Set<string>()
  const full=unitLabel.trim()
  if(full.length>=2)tokens.add(full)
  const base=extractUnitTopic(full)
  if(base.length>=2)tokens.add(base)
  const strippedBase=base.replace(/(?:基础|初步|入门|综合复习)$/,"").trim()
  if(strippedBase.length>=3)tokens.add(strippedBase)
  const parenMatches=full.matchAll(/[（(]([^()（）]+)[）)]/g)
  for(const m of parenMatches){
    for(const part of m[1].split(/[/、,，;；与和]/)){
      const t=part.trim()
      if(t.length>=3)tokens.add(t)
    }
  }
  return Array.from(tokens)
}
function pruneUncheckedUnitFromFocusNote(note:string|undefined,removedUnit:string,remainingUnits:string[]):string{
  const trimmed=(note??"").trim()
  if(!trimmed)return ""
  const remainingTokens=new Set(remainingUnits.flatMap(extractUnitMatchTokens))
  const removedTokens=extractUnitMatchTokens(removedUnit).filter(t=>!remainingTokens.has(t))
  if(!removedTokens.length)return trimmed
  const lowerNote=trimmed.toLowerCase()
  if(!removedTokens.some(t=>lowerNote.includes(t.toLowerCase())))return trimmed
  const keptClauses=trimmed
    .split(/[，,；;。]+/)
    .map(c=>c.trim())
    .filter(c=>c&&!removedTokens.some(t=>c.toLowerCase().includes(t.toLowerCase())))
  return keptClauses.join("，")
}
function writeScopeOverride(storageKey:string,value:ScopeOverride){
  try{
    const hasAny=Boolean(
      value.selectedUnits?.length
      ||value.extraForbiddenTopics?.length
      ||value.focusNote?.trim()
    )
    if(hasAny)localStorage.setItem(storageKey,JSON.stringify(value))
    else localStorage.removeItem(storageKey)
  }catch{/* keep in memory */}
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
  const {model,panel,openSettings}=useConnection(p.offline)
  const [busy,setBusy]=useState("")
  const [aiGenerating,setAiGenerating]=useState(false)
  const [aiElapsedSec,setAiElapsedSec]=useState(0)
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
  const [pendingIsSample,setPendingIsSample]=useState(false)
  const [reviewHighlightId,setReviewHighlightId]=useState<string|null>(null)
  const [ignoredIssueIds,setIgnoredIssueIds]=useState<string[]>([])
  const [copiedIssueId,setCopiedIssueId]=useState("")
  const [copyFeedback,setCopyFeedback]=useState("")
  const [excludedSectionIds,setExcludedSectionIds]=useState<string[]>([])
  const [scopeOpen,setScopeOpen]=useState(false)
  const [scopeOverride,setScopeOverride]=useState<ScopeOverride>({})
  const [forbiddenInput,setForbiddenInput]=useState("")
  const [savedAuthoringSpec,setSavedAuthoringSpec]=useState<PaperSpec|null>(()=>{
    try{
      const rawSpec=remembered("authoringSpec")
      if(!rawSpec)return null
      const parsed=JSON.parse(rawSpec)
      return parsed&&typeof parsed==="object"&&Array.isArray(parsed.sections)?parsed as PaperSpec:null
    }catch{return null}
  })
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
  const referenceMaterial=[
    source,
    p.paper&&!p.variant?supplementContext(p.paper):"",
  ].filter(Boolean).join("\n\n")
  const scopeContext=[mergedRequirement,edition].filter(Boolean).join(" ")
  const defaultScope=resolveDefaultScope(kind,selectedGrade,scopeContext)
  const effectiveStage=defaultScope?.stage??resolveEducationStage(selectedGrade,scopeContext)??gradeStage
  const scopeStorageKey=`paper.scopeOverride.${effectiveStage}.${kind}.${selectedGrade||"default"}`
  const lastScopeStorageKey=useRef("")
  useEffect(()=>{
    if(lastScopeStorageKey.current===scopeStorageKey)return
    lastScopeStorageKey.current=scopeStorageKey
    setScopeOverride(readScopeOverride(scopeStorageKey))
    setForbiddenInput("")
  },[scopeStorageKey])
  const defaultScopeUnits=defaultScope?.units??[]
  const hasCustomUnits=Boolean(
    defaultScopeUnits.length>0
    &&scopeOverride.selectedUnits?.length
    &&!(scopeOverride.selectedUnits.length===defaultScopeUnits.length&&defaultScopeUnits.every(u=>scopeOverride.selectedUnits!.includes(u)))
  )
  const hasCustomScope=Boolean(
    hasCustomUnits
    ||scopeOverride.extraForbiddenTopics?.length
    ||scopeOverride.focusNote?.trim()
  )
  function updateScopeOverride(updater:(prev:ScopeOverride)=>ScopeOverride){
    setScopeOverride(prev=>{
      const next=updater(prev)
      writeScopeOverride(scopeStorageKey,next)
      return next
    })
  }
  function toggleScopeUnit(unitLabel:string){
    const defaults=defaultScope?.units??[]
    if(!defaults.length)return
    updateScopeOverride(prev=>{
      const current=prev.selectedUnits?.length?prev.selectedUnits:defaults
      const exists=current.includes(unitLabel)
      if(exists&&current.length<=1)return prev
      const nextList=exists
        ? current.filter(u=>u!==unitLabel)
        : defaults.filter(u=>current.includes(u)||u===unitLabel)
      const isAllDefault=nextList.length===defaults.length&&defaults.every(u=>nextList.includes(u))
      const next={...prev}
      if(isAllDefault)delete next.selectedUnits
      else next.selectedUnits=nextList
      if(exists&&next.focusNote?.trim()){
        const syncedNote=pruneUncheckedUnitFromFocusNote(next.focusNote,unitLabel,nextList)
        if(syncedNote)next.focusNote=syncedNote
        else delete next.focusNote
      }
      return next
    })
  }
  function addForbiddenTag(){
    const parts=forbiddenInput.split(/[,，、;；]/).map(s=>s.trim()).filter(Boolean)
    if(!parts.length)return
    updateScopeOverride(prev=>{
      const existing=prev.extraForbiddenTopics??[]
      const merged=Array.from(new Set([...existing,...parts]))
      return {...prev,extraForbiddenTopics:merged}
    })
    setForbiddenInput("")
  }
  function removeForbiddenTag(tag:string){
    updateScopeOverride(prev=>{
      const nextList=(prev.extraForbiddenTopics??[]).filter(t=>t!==tag)
      const next={...prev}
      if(nextList.length>0)next.extraForbiddenTopics=nextList
      else delete next.extraForbiddenTopics
      return next
    })
  }
  function updateScopeFocusNote(val:string){
    updateScopeOverride(prev=>{
      const next={...prev}
      if(val.trim())next.focusNote=val
      else delete next.focusNote
      return next
    })
  }
  function resetScopeOverride(){
    setScopeOverride({})
    setForbiddenInput("")
    writeScopeOverride(scopeStorageKey,{})
  }
  const authoringInput:AuthoringInput={
    subjectId:kind,
    ...(selectedGrade?{grade:selectedGrade}:{}),
    ...(region.trim()?{region:region.trim()}:{}),
    ...(edition.trim()?{edition:edition.trim()}:{}),
    ...(scene?{mode:scene}:{}),
    ...(scene==="综合试卷"?{examType:"综合试卷"}:{}),
    requirement:mergedRequirement,
    ...(referenceMaterial?{referenceMaterial}:{}),
    ...(unit.trim()?{units:unit.split(/[,，、;；]/).map(s=>s.trim()).filter(Boolean)}:{}),
    ...(hasCustomScope?{scopeOverride}:{}),
  }
  const baseBundle=buildAuthoringBundle(authoringInput)
  const baseBlueprintKey=baseBundle.spec.blueprintSource?.id||""
  const lastBlueprintKey=useRef(baseBlueprintKey)
  useEffect(()=>{
    if(lastBlueprintKey.current!==baseBlueprintKey){
      lastBlueprintKey.current=baseBlueprintKey
      setExcludedSectionIds([])
    }
  },[baseBlueprintKey])
  const bundle=applySectionExclusions(baseBundle,excludedSectionIds)
  const prompt=bundle.externalPrompt
  const apiPrompt=bundle.apiPrompt
  function persistAuthoringSpec(nextSpec:PaperSpec|null){
    setSavedAuthoringSpec(nextSpec)
    try{
      if(nextSpec&&nextSpec.sections.length>0)sessionStorage.setItem("paper.authoringSpec",JSON.stringify(nextSpec))
      else sessionStorage.removeItem("paper.authoringSpec")
    }catch{/* keep in memory */}
  }
  function toggleSectionExclusion(secId:string){
    setExcludedSectionIds(prev=>prev.includes(secId)?prev.filter(id=>id!==secId):[...prev,secId])
  }
  function restoreDefaultSections(){
    setExcludedSectionIds([])
  }

  useEffect(()=>{if(!p.variant)remember(wishKey,text)},[text,wishKey,p.variant])
  useEffect(()=>remember("raw",raw),[raw])
  useEffect(()=>{
    if(!aiGenerating){
      setAiElapsedSec(0)
      return
    }
    const startedAt=Date.now()
    setAiElapsedSec(0)
    const timer=window.setInterval(()=>{
      setAiElapsedSec(Math.max(1,Math.floor((Date.now()-startedAt)/1000)))
    },1000)
    return ()=>window.clearInterval(timer)
  },[aiGenerating])
  function working(msg:string){lock.current=!!msg; setBusy(msg);p.working(!!msg)}
  async function organize(value:string,subj=kind,truncated=false,warning="",minutes?:number,tokenNote=""){
    setRaw(value);remember("raw",value);setPaste(true);setError("");setPending(undefined);setReviewHighlightId(null);setIgnoredIssueIds([]);setCopiedIssueId("");setCopyFeedback("");setUsageNote(tokenNote)
    working("正在整理试题…")
    try{
      const opts={subject_id:subj,entry:"paste" as const,...p.profile}
      const result=await parseDraft(value,opts,p.offline)
      if(!result.summary.question_count)throw Error("还没找到题号。请保留原文，检查每道题是否以 1. 这样的编号开头。")
      const sample=value===SAMPLE_MATH||value===SAMPLE_ENGLISH
      setPendingIsSample(sample)
      if(!sample){
        const grade=assistant ? assistant.grade : paste ? choices[0] : selectedGrade
        const time=assistant ? assistant.duration : paste ? choices[2] : duration
        if(grade)result.draft.meta.grade=grade
        const parsedTime=time?parseInt(time.replace(/\D+/g,""),10):NaN
        if(Number.isFinite(parsedTime)&&parsedTime>0)result.draft.meta.minutes=parsedTime
        else if(minutes)result.draft.meta.minutes=minutes
      }
      const activeSpecForOrganize=!sample&&activeAuthoringSpec&&activeAuthoringSpec.sections.length>0?activeAuthoringSpec:null
      const quickReconcile=reconcileDocument(result.draft,activeSpecForOrganize,{originalNumbers:result.summary.original_numbers})
      const needsReviewCard=Boolean(
        p.current
        ||warning
        ||truncated
        ||result.summary.unparsed_count
        ||activeSpecForOrganize
        ||quickReconcile.issues.length>0
      )
      if(needsReviewCard){
        setPending(result)
        if(warning)setError(warning)
        else if(truncated)setError("回答可能不完整，请对照原文检查。")
      }else {setRaw("");remember("raw","");setUsageNote("");p.done(result,"new",tokenNote)}
    }catch(e){setError(e instanceof Error?e.message:"暂时无法整理，请检查原文。")}
    finally{working("")}
  }
  async function generate(content:string,subjectId=assistant?.subject??kind){
    if(lock.current)return
    setAiGenerating(true)
    working("正在出题，请稍候…");setError("");setUsageNote("")
    try{
      const isSupplement = Boolean(p.paper && !p.variant);
      const response=await fetch("/api/ai/generate",{
        signal:AbortSignal.timeout(300_000),method:"POST",
        headers:{"Content-Type":"application/json","X-Paper-Action":"generate"},
        body:JSON.stringify({
          prompt:content,
          subject_id:subjectId,
          authoring_v2:true,
          ...(isSupplement?{limits:{truncate_count:true},raw_requirement:text.trim()}:{}),
        })
      })
      const data=await response.json()
      if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:"暂时无法出题，要求已保留，请稍后再试。")
      if(data.clarify){setAiGenerating(false);setReply("");setQuestion(data.clarify);working("");return}
      if(typeof data.text!=="string"||!data.text.trim())throw Error("未收到试题，已保留要求。")
      setAiGenerating(false)
      setQuestion("")
      setGenerated(true)
      const tokenNote=formatTokenUsage(data)
      await organize(data.text,subjectId,data.truncated||data.needs_review,data.warning,data.minutes,tokenNote)
    }catch(e){
      setAiGenerating(false)
      working("")
      setError(e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError || e instanceof DOMException)
        ? e.message : "未收到试题，已保留要求。请先确认本次是否出题成功，再决定是否重试。")
    }
  }
  const allowed=!!(text.trim()||unit.trim()||source.trim())
  const review=!pages.ready||!!question
  const selectedChipSummary=choices.filter(Boolean).join(" · ")
  const conflict=Boolean((typed.grade&&choices[0]&&typed.grade!==choices[0])||(typed.duration&&choices[2]&&typed.duration!==choices[2]))
  function showPrompt(full=prompt,id=kind,summary=[getSubjectLabel(id),selectedGrade,choices[1],duration,unit,scene,text.match(/\d+\s*[道题]/)?.[0]].filter(Boolean).join(" · "),taskTier=bundle.taskTier){
    const saved=drafts[0]
    if(saved && saved.original===full && saved.subject===id){openDraft(0);return}
    if(saved && saved.full!==saved.original && !confirm("将保留手改稿，可从首页恢复。现在生成新稿？")){
      openDraft(0);return
    }
    setError("")
    storeDrafts([{full,original:full,subject:id,summary,grade:selectedGrade,duration,...(taskTier?{taskTier}:{})},...drafts.filter(d=>d.full!==d.original).slice(0,4)])
    setReviewing(true)
  }
  function start(direct:boolean){
    if(busy||lock.current)return
    if(scene==="错题变式"&&!source.trim()){setError("请先粘贴原题，或放入原题截图。");originalQuestion.current?.focus();return}
    if(conflict){area.current?.focus();return}
    if(!allowed){setError("再写一个考点，例如一般过去时。");area.current?.focus();return}
    persistAuthoringSpec(bundle.spec.sections.length>0?bundle.spec:null)
    if(!direct){showPrompt();return}
    const saved=drafts[0]
    if(saved && saved.full!==saved.original){
      if(saved.original===prompt){openDraft(0);void generate(saved.full);return}
      if(!confirm("本次只发送当前要求，手改提示词仍保留在本机。继续出题？"))return
    }
    void generate(apiPrompt)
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
      void generate(nextFull,nextSubject)
      return
    }
    const nextFollowup=[followup,addition].filter(Boolean).join("\n")
    const nextRequirement=[text.trim(),nextFollowup].filter(Boolean).join("\n")
    const nextKind=subject||inferSubjectFromText(nextRequirement)||"general"
    const nextBundle=applySectionExclusions(
      buildAuthoringBundle({
        ...authoringInput,
        subjectId:nextKind,
        requirement:nextRequirement,
      }),
      excludedSectionIds,
    )
    persistAuthoringSpec(nextBundle.spec.sections.length>0?nextBundle.spec:null)
    setFollowup(nextFollowup)
    void generate(nextBundle.apiPrompt,nextKind)
  }
  const disclosure="将发送要求、所选条件和参考材料"+(p.paper&&!p.variant?"、原卷摘要（含材料和题干节选）":"")+"给已连接的 AI。"
  const total=pending?computeNumbering(pending.draft).totalScore:0
  const reviewIssues=pending?describeReviewIssues(pending.draft,pending.checks.issues):[]
  const activeAuthoringSpec=bundle.spec.sections.length>0?bundle.spec:savedAuthoringSpec
  const activeReviewSpec=pending&&!pendingIsSample&&activeAuthoringSpec&&activeAuthoringSpec.sections.length>0?activeAuthoringSpec:null
  const reconcileResult=pending?reconcileDocument(pending.draft,activeReviewSpec,{originalNumbers:pending.summary.original_numbers}):null
  const visibleReconcileIssues=reconcileResult?reconcileResult.issues.filter(iss=>!ignoredIssueIds.includes(iss.id)):[]
  const specSectionIds=new Set(activeReviewSpec?.sections.map(s=>s.id)??[])
  const isRepairableIssue=(iss:ReconcileIssue)=>Boolean(
    activeReviewSpec
    &&iss.sectionId
    &&specSectionIds.has(iss.sectionId)
    &&(iss.kind==="structural_shortage"||iss.kind==="passage_blank_mismatch"||iss.kind==="writing_split_error"||iss.kind==="numbering_anomaly")
  )
  const hasBlockingReconcileIssues=Boolean(
    reconcileResult
    &&reconcileResult.status!=="complete"
    &&visibleReconcileIssues.length>0
  )
  function applyLocalWritingFix(issue:ReconcileIssue){
    if(!pending||!issue.sectionId)return
    const specSec=activeReviewSpec?.sections.find(s=>s.id===issue.sectionId)
    const docSec=pending.draft.sections.find(s=>s.id===issue.sectionId)
      || (specSec?pending.draft.sections.find(s=>s.section_type===specSec.type):undefined)
      || (issue.sectionTitle?pending.draft.sections.find(s=>s.title.includes(issue.sectionTitle!)||issue.sectionTitle!.includes(s.title)):undefined)
    if(!docSec)return
    const {doc:nextDoc,changed}=fixUnnumberedWritingLocally(pending.draft,docSec.id,issue.expectedPoints)
    if(!changed)return
    const nextQuestionCount=nextDoc.sections.reduce((s,sec)=>s+sec.groups.reduce((gs,g)=>gs+g.questions.length,0),0)
    setPending({
      ...pending,
      draft:nextDoc,
      summary:{
        ...pending.summary,
        question_count:nextQuestionCount,
        unparsed_count:(nextDoc.unparsed_blocks??[]).length,
      },
    })
  }
  async function copyRepairInstruction(issue:ReconcileIssue){
    if(!activeReviewSpec||!issue.sectionId)return
    const summary=summarizePaperSpec(activeReviewSpec)
    const specSec=activeReviewSpec.sections.find(s=>s.id===issue.sectionId)
    const scope=issue.recommendedScope||(specSec?recommendRepairScope(specSec.type).recommended:"section")
    const instruction=buildRepairPrompt(activeReviewSpec,summary,{
      id:`repair_${issue.id}`,
      specId:activeReviewSpec.id,
      specRevision:activeReviewSpec.revision,
      scope,
      targetSectionId:issue.sectionId,
      ...(issue.groupId?{targetGroupId:issue.groupId}:{}),
      reason:issue.message,
      createdAt:new Date().toISOString(),
    })
    try{
      await navigator.clipboard.writeText(instruction)
      setCopiedIssueId(issue.id)
      setCopyFeedback("已复制重做指令，直接发给豆包/Kimi/DeepSeek 等即可。")
    }catch{
      setCopyFeedback("当前环境不支持自动复制，请手动复制提示词。")
    }
  }
  const repairableIssues=visibleReconcileIssues.filter(isRepairableIssue)
  const repairableSectionIds=Array.from(new Set(repairableIssues.map(iss=>iss.sectionId!)))
  async function copyAllMissingRepairs(){
    if(!activeReviewSpec||repairableSectionIds.length===0)return
    const summary=summarizePaperSpec(activeReviewSpec)
    const instruction=buildBatchRepairPrompt(activeReviewSpec,summary,repairableSectionIds)
    try{
      await navigator.clipboard.writeText(instruction)
      setCopiedIssueId("__all__")
      setCopyFeedback(`已复制全部重做指令（共 ${repairableSectionIds.length} 个缺失模块），直接发给豆包/Kimi/DeepSeek 等即可。`)
    }catch{
      setCopyFeedback("当前环境不支持自动复制，请手动复制提示词。")
    }
  }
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
  const aiProgress = aiGenerating ? resolveAiProgressState(aiElapsedSec) : null
  const aiProgressCard = aiProgress ? (
    <div className="aiProgressCard" role="status" aria-live="polite" aria-label="内置 AI 出题进度">
      <div className="aiProgressHead">
        <span className="aiProgressTitle">
          <span className="aiProgressDot" aria-hidden="true" />
          <strong>内置 AI 正在出题</strong>
        </span>
        <span className="aiProgressTimer" data-testid="ai-elapsed-timer">{aiProgress.timerText}</span>
      </div>
      <div
        className="aiProgressTrack"
        role="progressbar"
        aria-label="AI 出题进度"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={aiProgress.percent}
      >
        <div className="aiProgressFill" style={{ width: `${aiProgress.percent}%` }} />
      </div>
      <div className="aiProgressStage">
        阶段 {aiProgress.stageIndex + 1}/{AI_GENERATE_STAGES.length} · {aiProgress.detail}
      </div>
      <div className="aiProgressSteps" aria-hidden="true">
        {AI_GENERATE_STAGES.map((st, idx) => {
          const stateClass =
            idx < aiProgress.stageIndex
              ? "is-done"
              : idx === aiProgress.stageIndex
                ? "is-active"
                : "is-pending"
          return (
            <span key={st.key} className={`aiProgressStep ${stateClass}`}>
              {idx < aiProgress.stageIndex ? "✓ " : `${idx + 1}. `}
              {st.short}
            </span>
          )
        })}
      </div>
    </div>
  ) : null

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
        {(()=>{
          const showBlueprint=bundle.spec.sections.length>0||(baseBundle.spec.sections.length>0&&excludedSectionIds.length>0)
          const showScopeBar=Boolean(defaultScope||hasCustomScope||showBlueprint)
          if(!showBlueprint&&!showScopeBar)return null
          const defaultUnits=defaultScope?.units??[]
          const activeUnits=scopeOverride.selectedUnits?.length?scopeOverride.selectedUnits:defaultUnits
          const defaultForbiddenCount=defaultScope?.forbiddenTopics.length??0
          const customForbidden=scopeOverride.extraForbiddenTopics??[]
          const scopeSummaryParts:string[]=[]
          if(defaultUnits.length>0){
            scopeSummaryParts.push(hasCustomUnits
              ? `已选 ${activeUnits.length}/${defaultUnits.length} 单元`
              : `${defaultUnits.length} 单元`)
          }else if(defaultScope){
            scopeSummaryParts.push(`${defaultScope.stageLabel}上限`)
          }else{
            scopeSummaryParts.push(`${STAGE_LABELS[effectiveStage]}范围`)
          }
          if(defaultForbiddenCount>0||customForbidden.length>0){
            scopeSummaryParts.push(customForbidden.length>0
              ? `${defaultForbiddenCount}+${customForbidden.length} 项禁考`
              : `${defaultForbiddenCount} 项禁考`)
          }
          if(scopeOverride.focusNote?.trim())scopeSummaryParts.push("含重点备注")
          const scopeStatusLabel=hasCustomScope?"已微调":"默认"
          const activeUnitHint=activeUnits.length>0?extractUnitTopic(activeUnits[0]):""
          const focusNotePlaceholder=activeUnitHint
            ? `例如：侧重「${activeUnitHint}」基础巩固，压轴题控制中等偏上`
            : "例如：侧重基础计算与生活情境，压轴题控制中等偏上"
          return <div className={`blueprintStrip${showBlueprint?"":" is-scope-only"}`} aria-label="参考卷面结构与命题范围">
            {showBlueprint&&<>
              <div className="blueprintMeta">
                {bundle.spec.blueprintSource&&<span className={`blueprintBadge is-${bundle.spec.blueprintSource.status}`}>{BLUEPRINT_SOURCE_LABELS[bundle.spec.blueprintSource.status]}</span>}
                {bundle.spec.sections.length>0
                  ? <strong>{bundle.summary.totalQuestions??"?"} 题 · {bundle.summary.totalPoints??"?"} 分</strong>
                  : <span>已切换为自由模式</span>}
                {excludedSectionIds.length>0&&<button type="button" className="blueprintRestore" onClick={restoreDefaultSections}>恢复默认结构</button>}
              </div>
              {bundle.spec.sections.length>0&&<div className="blueprintChips">
                {bundle.summary.sections.map(sec=><button key={sec.sectionId} type="button" className="blueprintChip"
                  title={`点击去掉「${sec.title}」`} onClick={()=>toggleSectionExclusion(sec.sectionId)}>
                  <span>{formatBlueprintChipLabel(sec)}</span>
                  <span aria-hidden="true">×</span>
                </button>)}
              </div>}
              {bundle.summary.targetTotalConflict&&<p className="blueprintConflict" role="alert">{bundle.summary.targetTotalConflict}</p>}
              {bundle.spec.unresolvedNotes&&bundle.spec.unresolvedNotes.length>0&&<p className="blueprintNote">部分文字要求未转为硬核对条件，已原话传给 AI</p>}
            </>}
            <div className={`scopeTuneBar${showBlueprint?" has-divider":""}`}>
              <div className="scopeTuneHead">
                <span className={`scopeSummaryText${hasCustomScope?" is-custom":""}`}>
                  <span className={`scopeStatusTag${hasCustomScope?" is-custom":""}`}>{scopeStatusLabel}</span>
                  <span className="scopeSummaryDetail">范围：{scopeSummaryParts.join(" · ")}</span>
                </span>
                <button type="button" className="scopeTuneToggle" aria-expanded={scopeOpen} onClick={()=>setScopeOpen(v=>!v)}>
                  {scopeOpen?"收起微调 ▴":"微调范围 ▾"}
                </button>
              </div>
              {scopeOpen&&<div className="scopeTunePanel">
                {defaultUnits.length>0&&<div className="scopeField">
                  <span className="scopeFieldLabel">考查单元（点选增减）</span>
                  <div className="scopeUnitChips" role="group" aria-label="考查单元勾选">
                    {defaultUnits.map(u=>{
                      const checked=activeUnits.includes(u)
                      return <button key={u} type="button" className={`scopeUnitChip${checked?" is-selected":""}`}
                        aria-pressed={checked} onClick={()=>toggleScopeUnit(u)}>
                        <span aria-hidden="true">{checked?"✓":"+"}</span>
                        <span>{u}</span>
                      </button>
                    })}
                  </div>
                </div>}
                <div className="scopeField">
                  <span className="scopeFieldLabel">自定义禁考知识点{defaultForbiddenCount>0?`（已自带 ${defaultForbiddenCount} 项默认超纲禁令）`:""}</span>
                  {customForbidden.length>0&&<div className="scopeTagList">
                    {customForbidden.map(tag=><span key={tag} className="scopeForbiddenTag">
                      <span>{tag}</span>
                      <button type="button" aria-label={`移除禁考词 ${tag}`} onClick={()=>removeForbiddenTag(tag)}>×</button>
                    </span>)}
                  </div>}
                  <div className="scopeTagInputRow">
                    <input type="text" aria-label="新增禁考知识点" value={forbiddenInput}
                      placeholder={forbiddenPlaceholderForSubject(kind)}
                      onChange={e=>setForbiddenInput(e.target.value)}
                      onKeyDown={e=>{if(e.key==="Enter"){e.preventDefault();addForbiddenTag()}}}/>
                    <button type="button" className="scopeAddBtn" disabled={!forbiddenInput.trim()} onClick={addForbiddenTag}>添加</button>
                  </div>
                </div>
                <div className="scopeField">
                  <label className="scopeFieldLabel">重点考查备注
                    <input type="text" aria-label="重点考查备注" value={scopeOverride.focusNote??""}
                      placeholder={focusNotePlaceholder}
                      onChange={e=>updateScopeFocusNote(e.target.value)}/>
                  </label>
                </div>
                <div className="scopeTuneFoot">
                  <small>已按「{STAGE_LABELS[effectiveStage]} · {getSubjectLabel(kind)}{selectedGrade?` · ${selectedGrade}`:""}」记住</small>
                  <button type="button" className="scopeResetBtn" disabled={!hasCustomScope} onClick={resetScopeOverride}>恢复默认</button>
                </div>
              </div>}
            </div>
          </div>
        })()}
        {aiProgressCard}
        {!aiProgressCard&&(error||busy||conflict)&&<div className="entryFeedback" role="status">{busy||error||"文字和快捷选项不一致，请修改要求或取消冲突的年级、时长。"}</div>}
        <div className="entryPaths">
          <div><button className={model ? "entrySecondaryBtn" : "stamp"} disabled={review||!!busy} onClick={()=>start(false)}>生成外部 AI 提示词</button>
            <small>复制给豆包/Kimi/DeepSeek 等，拿到纯文本贴回来自动排版</small></div>
          <div><button className={model ? "stamp" : "entrySecondaryBtn"} disabled={review||!model||!!busy} onClick={()=>start(true)}>AI 直接出题</button>
            <small>{model?"使用已连接的 AI 接口":"连接 AI 后可用"}</small></div>
          <div><button className="entrySecondaryBtn" disabled={!!busy} onClick={()=>{if(busy)return;setPaste(true);setError("")}}>粘贴已有试题</button>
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
          taskTier={assistant.taskTier??bundle.taskTier}
          onOpenSettings={p.offline?undefined:openSettings}
          paste={()=>{setSubject(assistant.subject);setPaste(true)}} back={()=>{setReviewing(false);setError("")}}/>
        {aiProgressCard}
        {model&&<><button disabled={review||!assistant.full.trim()} onClick={()=>generate(assistant.full===assistant.original?apiPrompt:assistant.full)}>AI 直接出题</button>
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
            <button className="stamp pasteSubmitBtn" disabled={!raw.trim()||!!busy} onClick={()=>organize(raw)}>{busy?"正在整理试题…":"整理并生成试卷"}</button></div>
          </div>
        </details>
        {pending&&<div className="guide reviewCard">
          {reconcileResult&&<div className={`reconcileBar is-${reconcileResult.status}`} aria-label="卷面核对状态">
            <div className="reconcileHead">
              <span className={`reconcileBadge is-${reconcileResult.status}`}>{RECONCILE_STATUS_LABELS[reconcileResult.status]}</span>
              {reconcileResult.expectedQuestions!==null&&<span className="reconcileCount">
                预计 {reconcileResult.expectedQuestions} 题 / {reconcileResult.expectedPoints??"?"} 分 · 实际 {reconcileResult.actualQuestions} 题 / {reconcileResult.actualPoints} 分
              </span>}
            </div>
            <div className="reconcileGlobalBar" role="group" aria-label="全局操作入口">
              {hasBlockingReconcileIssues?<>
                {repairableSectionIds.length>=2&&<button type="button" className="stamp reconcileBtnPrimary" onClick={()=>void copyAllMissingRepairs()}>
                  {copiedIssueId==="__all__"?"已复制全部重做指令":`一键复制全部重做指令（${repairableSectionIds.length}个模块）`}
                </button>}
                {repairableSectionIds.length===1&&repairableIssues[0]&&<button type="button" className="stamp reconcileBtnPrimary" onClick={()=>void copyRepairInstruction(repairableIssues[0])}>
                  {copiedIssueId===repairableIssues[0].id?"已复制重做指令":"一键复制重做指令"}
                </button>}
                <button type="button" className="reconcileExitBtn" onClick={()=>p.done(pending,p.current?"append":"new",usageNote,!appendSeparate)}>
                  {p.current?"忽略缺项，仍追加到当前试卷":"忽略缺项，仍生成试卷"}
                </button>
              </>:<>
                <button type="button" className="stamp reconcileBtnPrimary" onClick={()=>p.done(pending,p.current?"append":"new",usageNote,!appendSeparate)}>
                  {p.current?"追加到当前试卷 →":"生成试卷并预览导出 →"}
                </button>
              </>}
              <button type="button" className="reconcileSecondaryBtn" onClick={focusReviewSource}>查看或修改原文</button>
            </div>
            {reconcileResult.attributionHint&&<p className="reconcileAttribution" role="note">{reconcileResult.attributionHint}</p>}
            {reconcileResult.advisories&&reconcileResult.advisories.length>0&&<ul className="reconcileAdvisories" aria-label="质量提示">
              {reconcileResult.advisories.map(adv=><li key={adv.id} className={`reconcileAdvisory is-${adv.level}`}>
                <span>{adv.message}</span>
              </li>)}
            </ul>}
            {copyFeedback&&<p className="reconcileFeedback" role="status">{copyFeedback}</p>}
            {visibleReconcileIssues.length>0&&<div className="reconcileIssues">
              {visibleReconcileIssues.map(issue=>{
                const specSec=activeReviewSpec?.sections.find(s=>s.id===issue.sectionId)
                const scopeAdvice=specSec?recommendRepairScope(specSec.type):undefined
                const canRepair=isRepairableIssue(issue)
                return <div key={issue.id} className={`reconcileIssue is-${issue.kind}`}>
                  <div className="reconcileIssueText">
                    <p>{issue.message}</p>
                    {canRepair&&scopeAdvice?.warning&&<small className="reconcileScopeWarn">{scopeAdvice.warning}</small>}
                  </div>
                  <div className="reconcileIssueActions">
                    {issue.kind==="format_fixable"&&issue.canLocalFix&&issue.sectionId&&<button type="button" className="reconcileBtnPrimary" onClick={()=>applyLocalWritingFix(issue)}>一键本地整理</button>}
                    {(issue.kind==="score_mismatch"||issue.kind==="numbering_anomaly"||issue.kind==="writing_split_error")&&<button type="button" onClick={focusReviewSource}>查看或修改原文</button>}
                    {canRepair&&<button type="button" className={repairableSectionIds.length===1?"reconcileBtnPrimary":"reconcileBtnPrimary"} onClick={()=>void copyRepairInstruction(issue)}>{copiedIssueId===issue.id?"已复制重做指令":"复制该模块重做指令"}</button>}
                    <button type="button" onClick={()=>setIgnoredIssueIds(prev=>[...prev,issue.id])}>忽略并保留现有内容</button>
                  </div>
                </div>
              })}
            </div>}
          </div>}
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
            <button className={p.current||hasBlockingReconcileIssues?"reconcileExitBtn":"stamp"} onClick={()=>p.done(pending,"new",usageNote)}>{p.current?"新建独立试卷":hasBlockingReconcileIssues?"忽略缺项，仍生成试卷":"生成试卷并预览导出 →"}</button>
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
