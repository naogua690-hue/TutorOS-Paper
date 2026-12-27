import { audienceNames, formatDraftTime } from "../../../packages/paper-core/src/paperDisplay";
import { Suspense, lazy } from "react";
import { getPaper } from "../api";
import { SUBJECT_OPTIONS, getSubjectLabel } from "../constants";
import { canRedo, canUndo, createHistory, redoHistory, undoHistory } from "../../../packages/paper-core/src/history";
import { createEmptyDraft, updateMeta } from "../../../packages/paper-core/src/document";
import { projectDocumentForAudience } from "../../../packages/paper-core/src/filter";
import { RuntimeModeContext } from "./AssetImage";
import { Editor } from "./Editor";
import { ExportBar } from "./ExportBar";
import { Start } from "./Start";
import { appendPaper } from "../../../packages/paper-core/src/importHints";
import { RegionSpecDialog } from "./RegionSpecDialog";
import { Preview } from "./Preview";
import { previewIdentity } from "./workspace/printIdentity";
import "./paper.css";
import { usePaperHistory } from "./workspace/usePaperHistory";
import { useSession } from "./workspace/useSession";
import { usePreview } from "./workspace/usePreview";
import { useSave } from "./workspace/useSave";
import { useLibrary } from "./workspace/useLibrary";
import { useBackup } from "./workspace/useBackup";
import { usePrint } from "./workspace/usePrint";
import { useWorkspaceSync } from "./workspace/useWorkspaceSync";

const SyncDialog = lazy(() =>
  import("./SyncDialog").then((m) => ({ default: m.SyncDialog }))
);

const PREFLIGHT_SCOPE_LABELS: Record<string, string> = {
  paper: "整卷设置",
  section: "大题",
  group: "题组",
  question: "题目",
};

const P0_REASON_LABELS: Record<string, string> = {
  missing_diagram: "缺少题图",
  dangling_figure_ref: "缺少题图",
  missing_table: "缺少表格",
  dangling_table_ref: "缺少表格",
  option_conflict: "选项冲突",
  rubric_score_mismatch: "评分合计不符",
  rubric_render_conflict: "评分标注冲突",
  declared_total_score_mismatch: "卷面总分不符",
  subpart_score_sum_mismatch: "小问分值不符",
};

export function Workspace() {
  const paperHistory = usePaperHistory();
  const session = useSession(paperHistory);
  const preview = usePreview(paperHistory, session);
  const save = useSave(session, paperHistory, preview);
  const library = useLibrary(session, paperHistory, preview);
  const backup = useBackup(paperHistory, session, library);
  const print = usePrint(paperHistory, session, save);
  const workspaceSync = useWorkspaceSync(library, session, paperHistory);
  const {
    appendSection, audience, autoSaved, clearAutoSaveTimer, compactLayout, conflictCurrent,
    documentEpoch, editing, exporting, failedAutoSaveSnapshotRef, files, handleDocChange,
    handleProfileChange, highlightedId, isHome, jump, loadDocument, menuContainerRef, mobilePane,
    outlineOpen, p0BlockModal, paperList, pdfError, pdfLoading, pdfUrl, pendingAction, pendingPrint,
    preflightModal, previewKey, previewMode, previewOpen, printing, revisions, runWithDirtyGuard,
    runtimeMode, saving, screen, setAudience, setAutoSaved, setCompactLayout, setConflictCurrent,
    setDocumentEpoch, setFiles, setMobilePane, setOutlineOpen, setP0BlockModal, setPdfUrl,
    setPendingAction, setPendingPrint, setPreflightModal, setPreviewMode, setScreen,
    setShowConflictDiff, setShowDraftMenu, setShowKeys, setShowRegionDialog, setShowRevisionMenu,
    setShowSyncDialog, setStatusError, setSyncConfig, setToastMsg, setVariant, setWorking,
    showConflictDiff, showDraftMenu, showKeys, showRegionDialog, showRevisionMenu, showSyncDialog,
    showToast, silentSaving, statusError, syncConfig, toastMsg, variant, working,
  } = session;
  const {
    deleted, doc, history, identity, isDirty, isPersisted, issues, numbering, recovery, setClean,
    setDeleted, setHistory, setIsPersisted, setRecovery, snapshot,
  } = paperHistory;
  const {
    revokePdfUrl,
  } = preview;
  const {
    confirmDeleteId, draftSearch, draftSubjectFilter, filteredPaperList, handleConfirmDeletePaper,
    handleDuplicatePaper, handleOpenPaper, handleRestoreRevision, handleToggleDraftMenu,
    handleToggleRevisionMenu, refreshPaperList, setConfirmDeleteId, setDraftSearch,
    setDraftSubjectFilter,
  } = library;
  const {
    handleSave, handleSaveAsCopy,
  } = save;
  const {
    bundleInputRef, handleExportBundle, handleImportBundle,
  } = backup;
  const {
    beforePrint, handleExport, handleOfflineMobileDocx, handleOfflinePrintPdf,
  } = print;
  const {
    handleSyncResult,
  } = workspaceSync;
  function startBlank(id:string){
    loadDocument(createEmptyDraft(id))
    setIsPersisted(false)
    setPdfUrl(prev=>{revokePdfUrl(prev);return null})
  }
  const totalQuestions = numbering.questionCount;
  const hasKnownSubject = SUBJECT_OPTIONS.some((s) => s.value === doc.meta.subject_id);

  return (
    <RuntimeModeContext.Provider value={runtimeMode}>
    <div className="app-shell" ref={el => { if (el) el.inert = saving && !silentSaving; }}>
      {/* 顶栏 */}
      <header className="topbar">
        {editing?<button className="homeBack" onClick={()=>runWithDirtyGuard(()=>{
          clearAutoSaveTimer();
          failedAutoSaveSnapshotRef.current = null;
          setAutoSaved(false);
          setScreen("home");setMobilePane("edit");setPreviewMode("content");void refreshPaperList()
          const empty=createEmptyDraft("math")
          setHistory(createHistory({doc:empty,issues:[]}))
          setClean(empty);setIsPersisted(false)
          setPdfUrl(prev=>{revokePdfUrl(prev);return null})
        })}>‹ 首页</button>:<span className="wordmark"><img width="35" height="35" src="/paper-96.png" alt="" /> TutorOS Paper</span>}
        {editing&&<>
        <input
          className="title-input"
          aria-label="卷名"
          value={doc.meta.title}
          placeholder="输入试卷名称"
          onChange={(e) =>
            handleDocChange(updateMeta(doc, { title: e.target.value }))
          }
        />

        <button className="saveStatus" aria-live="polite" disabled={saving}
          title="点击立即保存（Ctrl+S）" onClick={() => void handleSave()}>
          {saving
            ? "保存中..."
            : isDirty
              ? "待保存"
              : !isPersisted
                ? "保存"
                : runtimeMode === "offline"
                  ? <>{autoSaved ? "已自动保存" : "已保存"}<span className="saveLocation">在本机</span></>
                  : autoSaved ? "已自动保存" : "已保存"}
        </button>
        <button className="stamp" disabled={!totalQuestions&&!previewOpen} onClick={()=>{
          setMobilePane(previewOpen?"edit":"preview")
          setPreviewMode(previewOpen||runtimeMode==="offline"?"content":"print")
        }}>{previewOpen?"返回编辑":"预览与导出"}</button>
        </>}
        <div className="fileAnchor" ref={menuContainerRef}>
          <button disabled={working} onClick={()=>{setFiles(!files);setShowDraftMenu(false);setShowRevisionMenu(false)}}>{editing?"更多":"文件"} ▾</button>
          {!editing&&<button disabled={working} onClick={()=>{setFiles(false);void handleToggleDraftMenu()}}>我的试卷</button>}
          {showDraftMenu && (
            <div className="popover-menu popover-menu-wide">
              <div className="draft-filter-bar">
                <input
                  type="search"
                  className="input input-xs"
                  placeholder="搜索标题..."
                  value={draftSearch}
                  onChange={(e) => setDraftSearch(e.target.value)}
                />
                <select
                  className="select input-xs"
                  aria-label="按学科筛选"
                  value={draftSubjectFilter}
                  onChange={(e) => setDraftSubjectFilter(e.target.value)}
                >
                  <option value="all">全部学科</option>
                  {SUBJECT_OPTIONS.map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </div>
              {filteredPaperList.length === 0 ? (
                <div className="muted" style={{ padding: 10 }}>
                  {paperList.length === 0 ? "暂无已保存的试卷" : "没有找到匹配的试卷"}
                </div>
              ) : (
                filteredPaperList.map((p) => {
                  const isActive = p.id === doc.meta.id && isPersisted;
                  const confirming = confirmDeleteId === p.id;
                  return (
                    <div key={p.id} className={`draft-row ${isActive ? "active" : ""}`}>
                      <button
                        type="button"
                        className="draft-row-main"
                        onClick={() => handleOpenPaper(p.id)}
                      >
                        <span className="popover-item-title">{p.title || p.id}</span>
                        <span className="draft-row-meta">
                          <span>{getSubjectLabel(p.subject_id)}</span>
                          {p.updated_at && <span>{formatDraftTime(p.updated_at)}</span>}
                        </span>
                      </button>
                      <div className="draft-row-actions">
                        {confirming ? (
                          <>
                            <button
                              type="button"
                              className="btn btn-xs btn-ghost-danger"
                              onClick={() => void handleConfirmDeletePaper(p.id)}
                            >
                              确认删除
                            </button>
                            <button
                              type="button"
                              className="btn btn-xs"
                              onClick={() => setConfirmDeleteId(null)}
                            >
                              取消
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              className="btn btn-xs"
                              title="复制副本"
                              onClick={() => void handleDuplicatePaper(p.id)}
                            >
                              复制
                            </button>
                            {runtimeMode === "offline" && (
                              <button
                                type="button"
                                className="btn btn-xs btn-ghost-danger"
                                title="删除本地草稿"
                                onClick={() => setConfirmDeleteId(p.id)}
                              >
                                删除
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}

          {files&&<div className="fileMenu">
          {editing&&<button className="btn" onClick={()=>{setFiles(false);void handleToggleDraftMenu()}}>切换试卷</button>}
          {editing&&<button type="button" className="btn editToolsMobileOnly" onClick={()=>{setFiles(false);appendSection()}}>添加大题</button>}
          {editing&&<button className="btn" onClick={()=>{setFiles(false);setShowRegionDialog(true)}}>存为地区模板</button>}
          {isPersisted && (
            <div style={{ position: "relative" }}>
              <button type="button" className="btn btn-sm" onClick={handleToggleRevisionMenu}>
                历史版本 ▾
              </button>
              {showRevisionMenu && (
                <div className="popover-menu">
                  {revisions.length === 0 ? (
                    <div className="muted" style={{ padding: 10 }}>
                      暂无历史版本
                    </div>
                  ) : (
                    revisions.map((rev) => (
                      <button
                        key={rev.revision}
                        type="button"
                        className={`popover-item ${rev.revision === doc.meta.revision ? "active" : ""}`}
                        disabled={rev.revision === doc.meta.revision}
                        onClick={() => handleRestoreRevision(rev)}
                      >
                        <span>
                          第 {rev.revision} 稿
                          {rev.revision === doc.meta.revision ? "（当前）" : ""}
                        </span>
                        <span className="muted">
                          {rev.updated_at ? formatDraftTime(rev.updated_at) : ""}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>
          )}

          <button
            type="button"
            className="btn btn-sm"
            onClick={() =>
              runWithDirtyGuard(() => {
                loadDocument(createEmptyDraft(doc.meta.subject_id));
                setIsPersisted(false);
                setPdfUrl((prev) => {
                  revokePdfUrl(prev);
                  return null;
                });
              })
            }
          >
            手动建卷
          </button>

          <button
            type="button"
            className="btn btn-sm"
            disabled={!isPersisted}
            title="导出整卷备份文件"
            onClick={() => void handleExportBundle()}
          >
            导出整卷备份
          </button>

          <button
            type="button"
            className="btn btn-sm"
            title="导入整卷备份文件"
            onClick={() => bundleInputRef.current?.click()}
          >
            打开整卷备份
          </button>
          <input
            ref={bundleInputRef}
            type="file"
            accept=".zip,.paper.zip"
            style={{ display: "none" }}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) runWithDirtyGuard(()=>void handleImportBundle(file));
            }}
          />

          <button
            type="button"
            className="btn btn-sm"
            title="在自己的设备间同步试卷"
            onClick={() => {setFiles(false);setShowSyncDialog(true)}}
          >
            多端同步{syncConfig?.revoked ? " !" : ""}
          </button>
          {editing&&<div className="mobileExports" onClick={()=>setFiles(false)}>
            <button type="button" className="btn btn-sm"
              onClick={() => beforePrint(() => void handleOfflineMobileDocx(), `离线导出${audienceNames[audience]} Word`)}
            >
              离线{audienceNames[audience]} Word
            </button>
            {runtimeMode === "desktop" && <small>离线版在本机简排，正式打印请用预览中的下载。</small>}
            {runtimeMode === "offline" && (
              <>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => beforePrint(() => handleOfflinePrintPdf(), "离线打印/PDF")}
                >
                  打印/PDF
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => beforePrint(() => {
                    const snapshot = projectDocumentForAudience(doc as any, audience);
                    void import("../mobilePdf")
                      .then(({ exportTypstSourceFile }) =>
                        exportTypstSourceFile(snapshot, `${doc.meta.title || "paper"}-${audience}.typ`)
                      )
                      .then((res) => {
                        if (res.isZip && res.missingAssetIds.length > 0) {
                          setToastMsg(
                            `已导出排版文件包（含 ${res.assetCount} 张图片文件，另有 ${res.missingAssetIds.length} 张尚未下载）`
                          );
                        } else if (res.isZip) {
                          setToastMsg(`已导出排版文件包（含 ${res.assetCount} 张图片文件）`);
                        } else if (res.missingAssetIds.length > 0) {
                          setToastMsg(
                            `已导出排版文件（${res.missingAssetIds.length} 张图片尚未下载，未打包图片）`
                          );
                        } else {
                          setToastMsg("已导出排版文件");
                        }
                      })
                      .catch((err) => {
                        setStatusError(err instanceof Error ? err.message : "导出排版文件失败");
                      });
                  })}
                >
                  导出排版文件
                </button>
              </>
            )}
          </div>}
          </div>}
        </div>
      </header>

      {deleted && deleted.doc === snapshot && <div role="status" className="deleteNotice">
        已删除第 {deleted.number} 题
        <button onClick={() => setHistory(prev => prev.present.doc === deleted.doc ? undoHistory(prev) : prev)}>撤销</button>
      </div>}
      {(statusError || toastMsg) && <button className={`notice badge ${statusError ? "badge-error" : "badge-info"}`}
        onClick={() => { setStatusError(null); setToastMsg(null); }}>{statusError || toastMsg} ×</button>}

      {screen !== "edit"?<Start paper={screen==="add"?doc:undefined} variant={screen==="add"?variant:""} initial={screen} current={!isHome} subject={doc.meta.subject_id} profile={doc.meta.print_profile}
        resume={isHome&&recovery?()=>{
          startBlank(recovery.meta.subject_id)
          handleDocChange(updateMeta(recovery,{title:recovery.meta.title+"（恢复副本）"}),[])
          setRecovery(null)
          try{sessionStorage.removeItem("paper.recovery")}catch{}
        }:undefined}
        working={setWorking} recent={paperList} offline={runtimeMode==="offline"} open={handleOpenPaper}
        blank={startBlank} back={()=>setScreen("edit")}
        done={(result,mode,usageNote,mergeMatchingSections=true)=>{
          try{sessionStorage.removeItem("paper.raw")}catch{}
          const incoming=result.draft
          const create=()=>{
            startBlank(incoming.meta.subject_id)
            handleDocChange(incoming,result.checks.issues)
          }
          let appendNote=""
          if(mode==="new"){if(isHome)create();else runWithDirtyGuard(create)}
          else {
            if(mode==="append"){
              const appended=appendPaper(doc,incoming,result.checks.issues,{mergeMatchingSections},issues)
              handleDocChange(appended.doc,[...appended.existingIssues,...appended.issues])
              appendNote=appended.dedupNote||""
            }else handleDocChange(updateMeta(incoming,identity(doc.meta)),result.checks.issues)
            setDocumentEpoch(v=>v+1);setScreen("edit");setMobilePane("edit")
          }
          showToast("已整理 "+result.summary.question_count+" 道题"+(result.summary.missing_answer_count?"，其中 "+result.summary.missing_answer_count+" 题缺答案":"")+(appendNote?" · "+appendNote:"")+(usageNote?" · "+usageNote:""))
        }}/>:<>
      <div className="mobile-tabs">
        <button type="button" className="btn btn-sm" onClick={()=>setMobilePane(mobilePane==="outline"?"edit":"outline")}>{mobilePane==="outline"?"回到试卷":"大纲"}</button>
      </div>

      <main className={`workspace-main ${outlineOpen ? "" : "hide-outline"} ${previewOpen ? "proof" : "compose"}`}>
        <aside className={`pane outline ${mobilePane !== "outline" ? "pane-hidden-mobile" : ""}`}>
          <button className="rail-toggle" aria-expanded={outlineOpen} onClick={() => setOutlineOpen(!outlineOpen)}>
            {outlineOpen ? "‹ 收起大纲" : "› 展开大纲"}
          </button>
          <nav className="pane-scroll" aria-label="试卷大纲">
            {!numbering.sections.length && <p className="muted">添加大题后，可按题号跳转。</p>}
            {numbering.sections.map(sec => (
              <div key={sec.sectionId} className="outline-section">
                <button onClick={() => jump(sec.sectionId)}>{sec.displayHeading}</button>
                <div className="muted">{sec.questionCount} 题 · {sec.totalScore} 分</div>
                <div className="jump-points">
                  {numbering.questions.filter(q => q.sectionId === sec.sectionId).map(q =>
                    <button key={q.questionId} aria-label={`跳到第 ${q.globalNo} 题`} aria-current={highlightedId === q.questionId}
                      onClick={() => jump(q.questionId)}>{q.globalNo}</button>)}
                </div>
              </div>
            ))}
          </nav>
          <footer>
            <strong>共 {totalQuestions} 题 · {numbering.totalScore} 分</strong>
          </footer>
        </aside>
        <section
          className={`pane pane-left ${mobilePane !== "edit" ? "pane-hidden-mobile" : ""}`}
        >
          <div className="editTools">
            <select
              className="select"
              aria-label="学科"
              value={doc.meta.subject_id}
              onChange={(e) =>
                handleDocChange(updateMeta(doc, { subject_id: e.target.value }))
              }
            >
              {!hasKnownSubject && (
                <option value={doc.meta.subject_id}>{doc.meta.subject_id}</option>
              )}
              {SUBJECT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <div className="topbar-group history-tools">
              <button className="btn btn-sm" title="撤销 Ctrl+Z" disabled={!canUndo(history)} onClick={() => setHistory(prev => undoHistory(prev))}>↶ 撤销</button>
              <button className="btn btn-sm" title="重做 Ctrl+Y / Ctrl+Shift+Z" disabled={!canRedo(history)} onClick={() => setHistory(prev => redoHistory(prev))}>↷ 重做</button>
            </div>

            <strong className="editTotal">{totalQuestions} 题 · {numbering.totalScore} 分</strong>
            <button onClick={()=>{setVariant("");setScreen("add")}}>＋ AI 补题</button>
            <button onClick={()=>setScreen("paste")}>粘贴试题</button>
            <button className="editToolsDesktopOnly" onClick={appendSection}>添加大题</button>
            <button aria-pressed={showKeys} onClick={()=>setShowKeys(!showKeys)}>{showKeys?"隐藏答案":"显示答案"}</button>
          </div>
          <div className="pane-scroll document-scroll"><div className="document-flow">
            <Editor key={documentEpoch} showKeys={showKeys} onVariant={source=>{setVariant(source);setScreen("add")}}
              doc={doc}
              issues={issues}
              highlightedId={highlightedId}
              onHighlight={jump}
              numbering={numbering}
              onDelete={(next, number) => {
                handleDocChange(next);
                setDeleted({ doc: next, number });
              }}
              onChange={handleDocChange}
              offlineMode={runtimeMode === "offline"}
            />
          </div></div>
        </section>

        <section
          className={`pane pane-right ${mobilePane !== "preview" ? "pane-hidden-mobile" : ""}`}
        >
          <Preview compact={compactLayout}
            doc={doc}
            isDirty={isDirty || !isPersisted}
            audience={audience}
            onAudienceChange={setAudience}
            mode={previewMode}
            onModeChange={setPreviewMode}
            onProfileChange={handleProfileChange}
            onSaveAndRefreshPdf={() => void handleSave()}
            saving={saving}
            pdfUrl={previewKey === previewIdentity(doc, audience, compactLayout) ? pdfUrl : null}
            pdfLoading={pdfLoading}
            pdfError={pdfError}
          />
          <ExportBar audience={audience} preset={doc.meta.print_profile.preset}
            disabled={saving} exporting={exporting} printing={printing}
            offlineMode={runtimeMode === "offline"}
            compact={compactLayout}
            onCompactChange={runtimeMode === "offline" ? undefined : setCompactLayout}
            onPrint={runtimeMode === "offline" ? undefined : () => beforePrint(() => void handleExport("pdf", false, doc, undefined, true), "打印试卷")}
            onExport={fmt => beforePrint(()=>{
              if(runtimeMode==="offline")return fmt==="word"?void handleOfflineMobileDocx():handleOfflinePrintPdf()
              void handleExport(fmt)
            }, fmt === "word" ? "导出 Word" : "导出 PDF")} />
        </section>
      </main></>}

      {p0BlockModal && (
        <div className="modal-backdrop">
          <div className="modal modal-p0-block" role="alertdialog" aria-modal="true" aria-label="P0 未就绪导出拦截">
            <div className="modal-header modal-header-p0">
              <span className="p0-red-dot" aria-hidden="true" />
              <span>印发前请核对以下 {p0BlockModal.items.length} 项</span>
            </div>
            <div className="modal-body">
              <p className="p0-lead">
                已暂停「{p0BlockModal.actionLabel}」。请核对以下问题，修正后再正式印发。
              </p>
              <ul className="p0-issue-list">
                {p0BlockModal.items.map((item, idx) => (
                  <li key={`${item.questionId}-${item.code}-${idx}`} className="p0-issue-item">
                    <div className="p0-issue-main">
                      <span className="p0-issue-badge">{P0_REASON_LABELS[item.code] || "P0 未就绪"}</span>
                      <strong className="p0-issue-qno">
                        {item.paper ? "整卷" : item.questionNo !== null ? `第 ${item.questionNo} 题` : "未就绪题"}
                      </strong>
                      <span className="p0-issue-msg">{item.message}</span>
                    </div>
                    {item.questionId && (
                      <button
                        type="button"
                        className="btn btn-sm p0-locate-btn"
                        onClick={() => {
                          const targetId = item.questionId;
                          setP0BlockModal(null);
                          jump(targetId);
                        }}
                      >
                        定位该题
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {p0BlockModal.confirmStep && (
                <div className="p0-confirm-box" role="alert">
                  <strong>二次确认（强制草稿导出）：</strong>
                  <span>
                    强制导出的文件包含上述未解决的问题，严禁直接用于正式考试印发，仅限内部核对草稿使用。确认继续吗？
                  </span>
                </div>
              )}
            </div>
            <div className="modal-footer">
              {!p0BlockModal.confirmStep ? (
                <>
                  <button
                    type="button"
                    className="btn"
                    onClick={() =>
                      setP0BlockModal((prev) => (prev ? { ...prev, confirmStep: true } : null))
                    }
                  >
                    仍要按草稿导出…
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    autoFocus
                    onClick={() => {
                      const firstId = p0BlockModal.items.find((x) => x.questionId)?.questionId;
                      setP0BlockModal(null);
                      if (firstId) jump(firstId);
                    }}
                  >
                    返回修改
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn btn-primary"
                    autoFocus
                    onClick={() => {
                      const firstId = p0BlockModal.items.find((x) => x.questionId)?.questionId;
                      setP0BlockModal(null);
                      if (firstId) jump(firstId);
                    }}
                  >
                    取消并返回修改
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => {
                      const run = p0BlockModal.run;
                      setP0BlockModal(null);
                      run(true);
                    }}
                  >
                    确认强制导出草稿
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {pendingPrint && <div className="modal-backdrop"><div className="modal" role="dialog" aria-modal="true" aria-label="核对未归位原文">
        <div className="modal-header">以下原文不会打印</div>
        <div className="modal-body">
          {doc.unparsed_blocks.map((b,i)=><pre key={i} className="raw-source-pre">{b.raw}</pre>)}
          当前共 {numbering.questionCount} 题，{numbering.totalScore} 分。请核对卷名与分值。
        </div>
        <div className="modal-footer">
          <button className="btn" onClick={()=>{setPendingPrint(null);pendingPrint.run()}}>
            {numbering.totalScore ? "跳过这些内容并导出" : "按无分练习导出"}
          </button>
          <button className="btn btn-primary" autoFocus onClick={()=>{setPendingPrint(null);jump("unparsed-0")}}>返回修正</button>
        </div>
      </div></div>}

      {/* 未保存确认弹窗 */}
      {pendingAction && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="modal-header">存在未保存修改</div>
            <div className="modal-body">
              当前试卷有尚未保存的修改，是否先保存再继续？
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn"
                onClick={() => setPendingAction(null)}
              >
                取消
              </button>
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => {
                  const act = pendingAction;
                  setPendingAction(null);
                  act();
                }}
              >
                放弃
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={async () => {
                  const ok = await handleSave();
                  if (ok) {
                    const act = pendingAction;
                    setPendingAction(null);
                    act(ok);
                  }
                }}
              >
                保存
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 409 版本冲突弹窗 */}
      {conflictCurrent && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="modal-header">另一窗口已更新试卷</div>
            <div className="modal-body">
              <p style={{ marginTop: 0 }}>
                你的修改仍保留在本页。可另存为副本，或载入最新稿。
              </p>
              {showConflictDiff && (
                <div className="conflict-diff-box">
                  <div>本地卷名：{doc.meta.title}</div>
                  <div>最新卷名：{conflictCurrent.meta.title}</div>
                  <div>最新更新时间：{formatDraftTime(conflictCurrent.meta.updated_at)}</div>
                </div>
              )}
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn"
                onClick={() => setShowConflictDiff((v) => !v)}
              >
                {showConflictDiff ? "收起差异" : "比较差异"}
              </button>
              <button
                type="button"
                className="btn"
                onClick={async () => {
                  const latest = conflictCurrent;
                  loadDocument(latest);
                  setIsPersisted(true);
                  setPdfUrl((prev) => {
                    revokePdfUrl(prev);
                    return null;
                  });
                  setConflictCurrent(null);
                  try {
                    const refreshed = await getPaper(latest.meta.id);
                    loadDocument(refreshed.document, refreshed.checks.issues);
                  } catch {
                    // keep latest if refresh fails
                  }
                }}
              >
                重新载入最新
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleSaveAsCopy}
              >
                另存副本
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 422 导出预检确认弹窗 */}
      {preflightModal && (
        <div className="modal-backdrop">
          <div className="modal">
            <div className="modal-header">导出前预检确认</div>
            <div className="modal-body">
              <p style={{ marginTop: 0 }}>{preflightModal.message}</p>
              <div style={{ fontSize: 13, marginBottom: 8 }}>
                <strong>将跳过以下异常项：</strong>
                <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                  {preflightModal.preflight.skipped.map((item, idx) => {
                    const scopeLabel = PREFLIGHT_SCOPE_LABELS[item.scope] || "试卷内容";
                    const targetLabel =
                      item.original_numbers.length > 0
                        ? `（原第 ${item.original_numbers.join("、")} 题）`
                        : "";
                    return (
                      <li key={idx}>
                        {scopeLabel}
                        {targetLabel}：{item.reasons.join("；")}
                      </li>
                    );
                  })}
                </ul>
              </div>
              {Object.keys(preflightModal.preflight.number_map).length > 0 && (
                <div style={{ fontSize: 12, marginBottom: 8 }}>
                  <strong>重编号映射：</strong>
                  {Object.entries(preflightModal.preflight.number_map)
                    .map(([orig, next]) => `原${orig}→新${next}`)
                    .join("，")}
                </div>
              )}
              <div className="muted">
                原总分：{preflightModal.preflight.original_total_score} 分 → 跳过后新总分：
                {preflightModal.preflight.new_total_score} 分（可印{" "}
                {preflightModal.preflight.printable_question_count}/
                {preflightModal.preflight.original_question_count} 题）
              </div>
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn"
                onClick={() => setPreflightModal(null)}
              >
                取消返回修复
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => handleExport(preflightModal.format, true, preflightModal.target, preflightModal.acknowledged, preflightModal.print)}
              >
                确认跳过并导出
              </button>
            </div>
          </div>
        </div>
      )}
      {showSyncDialog && (
        <Suspense fallback={null}>
          <SyncDialog
            open={showSyncDialog}
            onClose={() => setShowSyncDialog(false)}
            onConfigChange={setSyncConfig}
            onSyncResult={(res) => void handleSyncResult(res)}
          />
        </Suspense>
      )}
      <RegionSpecDialog
        open={showRegionDialog}
        offline={runtimeMode === "offline"}
        defaultRegion={(() => { try { return sessionStorage.getItem("paper.region") || ""; } catch { return ""; } })()}
        defaultSubjectId={doc.meta.subject_id}
        defaultGrade={doc.meta.grade || ""}
        currentDoc={doc}
        onClose={() => setShowRegionDialog(false)}
        onChanged={() => showToast("地区模板已更新")}
      />
    </div>
    </RuntimeModeContext.Provider>
  );
}
