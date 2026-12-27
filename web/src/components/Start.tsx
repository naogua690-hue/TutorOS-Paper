import { Batch } from "./start/Batch";
import { PaperSheet } from "./Preview";
import { formatDraftTime, gradeForStage, humanizeProtocolLine } from "../../../packages/paper-core/src/paperDisplay";
import { RegionSpecDialog } from "./RegionSpecDialog";
import { RegionPicker } from "./RegionPicker";
import { teachingModes } from "../../../packages/paper-core/src/prompt";
import {
  BLUEPRINT_SOURCE_LABELS, RECONCILE_STATUS_LABELS, STAGE_LABELS, formatBlueprintChipLabel,
  recommendRepairScope,
} from "../../../packages/paper-core/src/authoring/index";
import { importHint } from "../../../packages/paper-core/src/importHints";
import { PromptReview } from "./PromptReview";
import { SUBJECT_OPTIONS, getSubjectLabel } from "../constants";
import { PromptDialog } from "./PromptDialog";
import { SAMPLE_ENGLISH, SAMPLE_MATH } from "./samples";
import { remember, scenes, type Props } from "./start/requirements";
import { extractUnitTopic } from "./start/scope";
import { useRequirements } from "./start/useRequirements";
import { useScope } from "./start/useScope";
import { useBlueprint } from "./start/useBlueprint";
import { useImportReview } from "./start/useImportReview";
import { useGeneration } from "./start/useGeneration";
import { useRepair } from "./start/useRepair";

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

export function Start(p:Props){
  const requirements = useRequirements(p);
  const scope = useScope(p, requirements);
  const blueprint = useBlueprint(requirements, scope);
  const importReview = useImportReview(p, requirements, blueprint);
  const generation = useGeneration(p, requirements, importReview, scope, blueprint);
  const repair = useRepair(p, requirements, blueprint);
  const {
    activeSpec, aiElapsedSec, aiGenerating, appendSeparate, area, assistant, busy, chipsOpen,
    choices, copiedIssueId, copyFeedback, drafts, edition, error, excludedSectionIds,
    forbiddenInput, generated, gradeStage, inferred, kind, lock, matchKey, matchedSpec,
    mergedRequirement, model, openDraft, openSettings, originalQuestion, pages, panel, paste,
    pending, question, raw, rawInputRef, ref, region, reply, replyInputRef, reviewHighlightId,
    reviewSheetRef, reviewSourceRef, scene, scopeOpen, scopeOverride, selectedGrade,
    setAppendSeparate, setChipsOpen, setChoices, setEdition, setError, setForbiddenInput,
    setGenerated, setGradeStage, setIgnoredIssueIds, setIgnoredSpec, setPaste, setPending,
    setQuestion, setRaw, setRef, setRegion, setReply, setReviewHighlightId, setReviewing, setScene,
    setScopeOpen, setSpecDialogOpen, setSpecTick, setStageNote, setSubject, setText, setUnit,
    setUsageNote, specDialogOpen, specKey, stageNote, stationeryRef, storeDrafts, subject, text,
    unit, unmatchedGradeCount, usageNote,
  } = requirements;
  const {
    conflict, generate, review, selectedChipSummary, showPrompt, start, submitReply,
  } = generation;
  const {
    activeReviewSpec, adopt, applyLocalWritingFix, copyAllMissingRepairs, copyRepairInstruction,
    disclosure, focusReviewSource, hasBlockingReconcileIssues, isRepairableIssue,
    locateReviewTarget, reconcileResult, repairableIssues, repairableSectionIds, reviewIssues,
    total, visibleReconcileIssues,
  } = repair;
  const {
    apiPrompt, baseBundle, bundle, restoreDefaultSections, toggleSectionExclusion,
  } = blueprint;
  const {
    addForbiddenTag, context, defaultScope, effectiveStage, hasCustomScope, hasCustomUnits,
    removeForbiddenTag, resetScopeOverride, subjectContext, toggleScopeUnit, updateScopeFocusNote,
  } = scope;
  const {
    organize,
  } = importReview;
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
      {!p.current&&!paste&&!assistant&&!question&&<Batch spec={bundle.spec}
        canStart={!review&&!conflict&&!bundle.summary.targetTotalConflict&&bundle.summary.isCompleteSpec&&bundle.spec.sections.length>1}
        connected={!!model} busy={!!busy} working={importReview.working}
        review={(value,job)=>{
          blueprint.persistAuthoringSpec(job.spec)
          setGenerated(true)
          void organize(value,job.spec.subject,false,"",undefined,"",job)
        }}/>}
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
          const showBlueprint=Boolean(bundle.spec.unresolvedNotes?.length)||bundle.spec.sections.length>0||(baseBundle.spec.sections.length>0&&excludedSectionIds.length>0)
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
              {bundle.spec.unresolvedNotes&&bundle.spec.unresolvedNotes.length>0&&<p className="blueprintNote">{bundle.spec.unresolvedNotes.join(" ")}</p>}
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
        {model&&<><button disabled={review||!assistant.full.trim()} onClick={()=>generate(assistant.full===assistant.original&&assistant.original===bundle.externalPrompt?apiPrompt:assistant.full)}>AI 直接出题</button>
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
