import { formatTokenUsage } from "../../../../packages/paper-core/src/paperDisplay";
import { inferSubjectFromText, mergeFollowupRequirement, promptRequirement } from "../../../../packages/paper-core/src/prompt";
import { apiFromEditedDraft, applySectionExclusions, buildAuthoringBundle } from "../../../../packages/paper-core/src/authoring/index";
import { getSubjectLabel } from "../../constants";
import { type Props } from "./requirements";
import type { useRequirements } from "./useRequirements";
import type { useImportReview } from "./useImportReview";
import type { useScope } from "./useScope";
import type { useBlueprint } from "./useBlueprint";

export function useGeneration(
  p: Props,
  requirements: ReturnType<typeof useRequirements>,
  importReview: ReturnType<typeof useImportReview>,
  scope: ReturnType<typeof useScope>,
  blueprint: ReturnType<typeof useBlueprint>,
) {
  const {
    area, assistant, busy, choices, drafts, duration, excludedSectionIds, followup, kind, lock,
    openDraft, originalQuestion, pages, question, reply, scene, selectedGrade, setAiGenerating,
    setError, setFollowup, setGenerated, setQuestion, setReply, setReviewing, setUsageNote,
    storeDrafts, subject, text, typed, unit,
  } = requirements;
  const {
    organize, working,
  } = importReview;
  const {
    source,
  } = scope;
  const {
    apiPrompt, authoringInput, bundle, persistAuthoringSpec, prompt,
  } = blueprint;

  async function generate(content:string,subjectId=assistant?.subject??kind){
    if(lock.current)return
    setAiGenerating(true)
    working("正在出题，请稍候…");setError("");setUsageNote("")
    try{
      const original = assistant?.original ?? drafts.find(d=>d.full===content)?.original ?? prompt;
      const outgoing = apiFromEditedDraft(content, original, {...bundle.spec, subject:subjectId, requirement:promptRequirement(content).value});
      const isSupplement = Boolean(p.paper && !p.variant);
      const response=await fetch("/api/ai/generate",{
        signal:AbortSignal.timeout(300_000),method:"POST",
        headers:{"Content-Type":"application/json","X-Paper-Action":"generate"},
        body:JSON.stringify({
          prompt:outgoing,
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
      await organize(data.text,subjectId,data.truncated||data.needs_review,data.warning,data.minutes,tokenNote,undefined,isSupplement ? "" : promptRequirement(outgoing).value)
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

  return {
    conflict, generate, review, selectedChipSummary, showPrompt, start, submitReply,
  };
}
