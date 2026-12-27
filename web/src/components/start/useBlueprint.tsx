import { useEffect, useRef, useState } from "react";
import { applySectionExclusions, buildAuthoringBundle, summarizePaperSpec, type AuthoringInput, type PaperSpec } from "../../../../packages/paper-core/src/authoring/index";
import type { useRequirements } from "./useRequirements";
import type { useScope } from "./useScope";

export function useBlueprint(
  requirements: ReturnType<typeof useRequirements>,
  scope: ReturnType<typeof useScope>,
) {
  const {
    edition, excludedSectionIds, kind, mergedRequirement, region, savedAuthoringSpec, scene,
    scopeOverride, selectedGrade, setExcludedSectionIds, setSavedAuthoringSpec, unit,
  } = requirements;
  const {
    hasCustomScope, referenceMaterial,
  } = scope;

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
    if(nextSpec && summarizePaperSpec(nextSpec).targetTotalConflict) nextSpec=null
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

  const [reviewSpec,setReviewSpec]=useState<PaperSpec|null>(null)
  const activeAuthoringSpec=bundle.summary.targetTotalConflict ? null
    : bundle.spec.sections.length>0 ? bundle.spec
    : mergedRequirement.trim() ? null : savedAuthoringSpec

  return {
    reviewSpec,setReviewSpec,activeAuthoringSpec, apiPrompt, authoringInput, baseBundle, bundle, persistAuthoringSpec,
    prompt, restoreDefaultSections, toggleSectionExclusion,
  };
}
