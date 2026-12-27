import { useEffect, useRef, useState } from "react";
import type { ParseResponse } from "../../../../contracts/types";
import { usePages } from "../capture";
import { typedConditions } from "../../../../packages/paper-core/src/paperDisplay";
import { useConnection } from "../Connection";
import { type RegionSpecItem } from "../RegionSpecDialog";
import { inferSubjectFromText, regionSpecContextLine } from "../../../../packages/paper-core/src/prompt";
import { type PaperSpec, type ScopeOverride } from "../../../../packages/paper-core/src/authoring/index";
import { type PromptDraft } from "../PromptReview";
import { remember, remembered, scenes, type Props } from "./requirements";

export function useRequirements(
  p: Props,
) {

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

  return {
    activeSpec, aiElapsedSec, aiGenerating, appendSeparate, area, assistant, busy, chipsOpen,
    choices, copiedIssueId, copyFeedback, drafts, duration, edition, error, excludedSectionIds,
    followup, forbiddenInput, generated, gradeStage, ignoredIssueIds, inferred, kind, lock,
    matchKey, matchedSpec, mergedRequirement, model, openDraft, openSettings, originalQuestion,
    pages, panel, paste, pending, pendingIsSample, question, raw, rawInputRef, ref, region,
    regionNote, reply, replyInputRef, reviewHighlightId, reviewSheetRef, reviewSourceRef,
    savedAuthoringSpec, scene, scopeOpen, scopeOverride, selectedGrade, setAiGenerating,
    setAppendSeparate, setBusy, setChipsOpen, setChoices, setCopiedIssueId, setCopyFeedback,
    setEdition, setError, setExcludedSectionIds, setFollowup, setForbiddenInput, setGenerated,
    setGradeStage, setIgnoredIssueIds, setIgnoredSpec, setPaste, setPending, setPendingIsSample,
    setQuestion, setRaw, setRef, setRegion, setReply, setReviewHighlightId, setReviewing,
    setSavedAuthoringSpec, setScene, setScopeOpen, setScopeOverride, setSpecDialogOpen, setSpecTick,
    setStageNote, setSubject, setText, setUnit, setUsageNote, specDialogOpen, specKey, stageNote,
    stationeryRef, storeDrafts, subject, text, typed, unit, unmatchedGradeCount, usageNote,
  };
}
