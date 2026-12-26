import { useEffect, useRef } from "react";
import { supplementContext, teachingModes } from "../../../../packages/paper-core/src/prompt";
import { resolveDefaultScope, resolveEducationStage, type ScopeOverride } from "../../../../packages/paper-core/src/authoring/index";
import { getSubjectLabel } from "../../constants";
import { type Props } from "./requirements";
import { pruneUncheckedUnitFromFocusNote, readScopeOverride, writeScopeOverride } from "./scope";
import type { useRequirements } from "./useRequirements";

export function useScope(
  p: Props,
  requirements: ReturnType<typeof useRequirements>,
) {
  const {
    choices, edition, forbiddenInput, gradeStage, kind, mergedRequirement, pages, ref, region,
    regionNote, scene, scopeOverride, selectedGrade, setForbiddenInput, setScopeOverride, unit,
  } = requirements;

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

  return {
    addForbiddenTag, context, defaultScope, effectiveStage, hasCustomScope, hasCustomUnits,
    referenceMaterial, removeForbiddenTag, resetScopeOverride, source, subjectContext,
    toggleScopeUnit, updateScopeFocusNote,
  };
}
