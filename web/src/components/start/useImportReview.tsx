import type { PaperJob } from "../../../../packages/paper-core/src/generation/planner";
import { reviewPaper } from "../../../../packages/paper-core/src/generation/assembler";
import { parseDraft } from "../PasteImport";
import { promptRequirement } from "../../../../packages/paper-core/src/prompt";
import { checkAnswerPlan, reconcileDocument } from "../../../../packages/paper-core/src/authoring/index";
import { SAMPLE_ENGLISH, SAMPLE_MATH } from "../samples";
import { remember, type Props } from "./requirements";
import type { useRequirements } from "./useRequirements";
import type { useBlueprint } from "./useBlueprint";

export function useImportReview(
  p: Props,
  requirements: ReturnType<typeof useRequirements>,
  blueprint: ReturnType<typeof useBlueprint>,
) {
  const {
    assistant, choices, duration, kind, lock, paste, selectedGrade, setBusy, setCopiedIssueId,
    setCopyFeedback, setError, setIgnoredIssueIds, setPaste, setPending, setPendingIsSample, setRaw,
    setReviewHighlightId, setUsageNote,
  } = requirements;
  const {
    activeAuthoringSpec,
  } = blueprint;

  function working(msg:string){lock.current=!!msg; setBusy(msg);p.working(!!msg)}
  async function organize(value:string,subj=kind,truncated=false,warning="",minutes?:number,tokenNote="",job?:PaperJob,sourceRequirement?:string){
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
      if(job){
        result.draft.meta.grade=job.spec.grade
        const reqMinutes=job.spec.requirement.match(/(\d{1,3})\s*分钟/)
        const specMinutes=typeof job.spec.minutes==="number"&&job.spec.minutes>0&&job.spec.minutes<=600?job.spec.minutes:null
        if(specMinutes!==null)result.draft.meta.minutes=specMinutes
        else if(reqMinutes&&+reqMinutes[1]>0&&+reqMinutes[1]<=600)result.draft.meta.minutes=+reqMinutes[1]
        else delete result.draft.meta.minutes
        warning=reviewPaper(result.draft,job)
        blueprint.setReviewSpec(job.spec)
      }else blueprint.setReviewSpec(null)
      const activeSpecForOrganize=job?.spec??(!sample&&activeAuthoringSpec&&activeAuthoringSpec.sections.length>0?activeAuthoringSpec:null)
      if (!sample && !job && !activeSpecForOrganize && subj==="english") {
        const req=sourceRequirement ?? (assistant ? promptRequirement(assistant.full).value : "");
        const note=checkAnswerPlan(result.draft,req)
        if(note)warning=[warning,note].filter(Boolean).join(" ")
      }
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

  return {
    organize, working,
  };
}
