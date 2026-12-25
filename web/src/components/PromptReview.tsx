import { typedConditions } from "../../../packages/paper-core/src/paperDisplay"
import { promptRequirement } from "../../../packages/paper-core/src/prompt"
import type { TaskTierInfo } from "../../../packages/paper-core/src/authoring/index"
import { useRef, useState } from "react"
import { getSubjectLabel } from "../constants"

export type PromptDraft = { full:string; original:string; subject:string; summary:string; grade?:string; duration?:string; taskTier?:TaskTierInfo }

export function PromptReview({draft,change,paste,back,taskTier,onOpenSettings}:{
  draft: PromptDraft; change:(next:PromptDraft)=>void; paste:()=>void; back:()=>void
  taskTier?: TaskTierInfo; onOpenSettings?:()=>void
}){
  const [copied,setCopied]=useState("")
  const [manual,setManual]=useState(false)
  const details=useRef<HTMLDetailsElement>(null)
  const output=useRef<HTMLTextAreaElement>(null)
  const {full}=draft
  const activeTier=taskTier??draft.taskTier
  const requirement=promptRequirement(full)
  function edit(value:string){
    const typed=typedConditions(promptRequirement(value).value)
    const grade=typed.grade||draft.grade
    const duration=typed.duration||draft.duration
    const summary=draft.summary?.split(" · ").map(item=>
      item===draft.grade ? grade : item===draft.duration ? duration : item
    ).filter(Boolean).join(" · ")
    change({...draft,full:value,summary,grade,duration})
    setManual(false)
    setCopied("")
  }
  async function copy(){
    try{
      await navigator.clipboard.writeText(full)
      setCopied(full)
      setManual(false)
    }catch{
      if(details.current)details.current.open=true
      output.current?.focus()
      output.current?.select()
      setManual(true)
    }
  }
  const ready=!!full.trim()
  const isCopied=ready&&copied===full
  return <>
    <div className="reviewAlerts" role="status">
      {!ready&&<p>当前提示词为空，请填写出题要求后再复制。</p>}
      {manual&&<p>已选中全文，请按 Ctrl+C 或长按复制。</p>}
    </div>
    <strong>{draft.summary || getSubjectLabel(draft.subject)}</strong>
    {activeTier&&<div className={`taskTierBox is-${activeTier.tier}`} aria-label="推荐模型档位">
      <div className="taskTierHead">
        <span className={`taskTierBadge is-${activeTier.tier}`}>{activeTier.label}</span>
        <span className="taskTierHint">{activeTier.externalHint}</span>
      </div>
      {activeTier.tier==="strong_reasoning"&&onOpenSettings&&<p className="taskTierApiRow">
        <span>{activeTier.apiHint}</span>
        <button type="button" className="taskTierSettingsLink" onClick={onOpenSettings}>打开 AI 设置</button>
      </p>}
    </div>}
    <label className="briefEdit">出题要求
      <textarea className="source" placeholder="补充想练的内容或题量" value={requirement.value}
        onChange={e=>edit(requirement.update(e.target.value))}/>
    </label>
    <div className="promptActions">
      <button disabled={!ready} className={isCopied?"promptSecondaryBtn":"stamp"} onClick={copy}>{isCopied?"已复制完整提示词":"复制完整提示词"}</button>
      <button className={isCopied?"stamp":"promptSecondaryBtn"} onClick={paste}>{isCopied?"下一步：粘贴 AI 回答 →":"粘贴 AI 回答"}</button>
    </div>
    {activeTier&&<p className="taskTierDisclaimer">{activeTier.disclaimer}</p>}
    <details ref={details} className="fullPrompt">
      <summary>查看或修改完整提示词</summary>
      <textarea ref={output} aria-label="完整提示词" className="source" value={full} onChange={e=>edit(e.target.value)}/>
    </details>
    <button onClick={back}>返回修改</button>
  </>
}
