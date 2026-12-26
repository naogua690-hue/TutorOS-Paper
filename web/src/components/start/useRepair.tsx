import {
  buildBatchRepairPrompt, buildRepairPrompt, fixUnnumberedWritingLocally, recommendRepairScope,
  reconcileDocument, summarizePaperSpec, type ReconcileIssue,
} from "../../../../packages/paper-core/src/authoring/index";
import { describeReviewIssues, importHint, removeBlockIssue } from "../../../../packages/paper-core/src/importHints";
import { computeNumbering } from "../../../../packages/paper-core/src/numbering";
import { type Props } from "./requirements";
import type { useRequirements } from "./useRequirements";
import type { useBlueprint } from "./useBlueprint";

export function useRepair(
  p: Props,
  requirements: ReturnType<typeof useRequirements>,
  blueprint: ReturnType<typeof useBlueprint>,
) {
  const {
    ignoredIssueIds, pending, pendingIsSample, rawInputRef, reviewSheetRef, reviewSourceRef,
    setCopiedIssueId, setCopyFeedback, setPending, setReviewHighlightId,
  } = requirements;
  const activeAuthoringSpec=blueprint.reviewSpec??blueprint.activeAuthoringSpec;

  const disclosure="将发送要求、所选条件和参考材料"+(p.paper&&!p.variant?"、原卷摘要（含材料和题干节选）":"")+"给已连接的 AI。"
  const total=pending?computeNumbering(pending.draft).totalScore:0
  const reviewIssues=pending?describeReviewIssues(pending.draft,pending.checks.issues):[]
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

  return {
    activeReviewSpec, adopt, applyLocalWritingFix, copyAllMissingRepairs, copyRepairInstruction,
    disclosure, focusReviewSource, hasBlockingReconcileIssues, isRepairableIssue,
    locateReviewTarget, reconcileResult, repairableIssues, repairableSectionIds, reviewIssues,
    total, visibleReconcileIssues,
  };
}
