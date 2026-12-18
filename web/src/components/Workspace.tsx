import { useCallback, useEffect, useRef, useState } from "react";
import type {
  Audience,
  CheckIssue,
  ExportFormat,
  PaperDocument,
  PaperListItem,
  PreflightResult,
  PrintProfile,
  RevisionInfo,
} from "../../../contracts/types";
import {
  ApiError,
  createPaper,
  exportPaper,
  getPaper,
  listPapers,
  listRevisions,
  previewPaperPdf,
  restoreRevision,
  updatePaper,
} from "../api";
import { SUBJECT_OPTIONS } from "../constants";
import { Editor } from "./Editor";
import { ExportBar } from "./ExportBar";
import { PasteImport } from "./PasteImport";
import { Preview } from "./Preview";

function createEmptyDraft(subjectId = "math"): PaperDocument {
  const id = `paper_${Date.now().toString(36)}`;
  return {
    schema_version: "1.0",
    meta: {
      id,
      title: "未命名试卷",
      subject_id: subjectId,
      print_profile: { preset: "a4_1", show_binding_line: false },
      revision: 1,
      version_digest: "0".repeat(64),
      updated_at: new Date().toISOString(),
    },
    sources: [],
    sections: [],
    unparsed_blocks: [],
  };
}

export function Workspace() {
  const [doc, setDoc] = useState<PaperDocument>(() => createEmptyDraft("math"));
  const [isPersisted, setIsPersisted] = useState(false);
  const [isDirty, setIsDirty] = useState(false);
  const [issues, setIssues] = useState<CheckIssue[]>([]);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const [paperList, setPaperList] = useState<PaperListItem[]>([]);
  const [showDraftMenu, setShowDraftMenu] = useState(false);
  const [revisions, setRevisions] = useState<RevisionInfo[]>([]);
  const [showRevisionMenu, setShowRevisionMenu] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const menuContainerRef = useRef<HTMLDivElement | null>(null);

  // Preview state
  const [audience, setAudience] = useState<Audience>("student");
  const [previewMode, setPreviewMode] = useState<"content" | "print">("content");
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [pdfStale, setPdfStale] = useState(false);
  const previewSeqRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);

  // Export state
  const [exporting, setExporting] = useState<ExportFormat | null>(null);
  const [preflightModal, setPreflightModal] = useState<{
    format: ExportFormat;
    preflight: PreflightResult;
    message: string;
  } | null>(null);

  // Dirty guard modal
  const [pendingAction, setPendingAction] = useState<(() => void) | null>(null);

  // 409 Conflict modal
  const [conflictCurrent, setConflictCurrent] = useState<PaperDocument | null>(null);
  const [showConflictDiff, setShowConflictDiff] = useState(false);

  // Mobile pane switcher
  const [mobilePane, setMobilePane] = useState<"edit" | "preview">("edit");

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
  }, []);

  useEffect(() => {
    if (!toastMsg) return;
    const timer = window.setTimeout(() => setToastMsg(null), 2600);
    return () => window.clearTimeout(timer);
  }, [toastMsg]);

  // Close popovers on outside click or Escape
  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (menuContainerRef.current && !menuContainerRef.current.contains(e.target as Node)) {
        setShowDraftMenu(false);
        setShowRevisionMenu(false);
      }
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setShowDraftMenu(false);
        setShowRevisionMenu(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, []);

  // Warn before leaving page with unsaved changes
  useEffect(() => {
    function handleBeforeUnload(e: BeforeUnloadEvent) {
      if (isDirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  const revokePdfUrl = useCallback((url: string | null) => {
    if (url) URL.revokeObjectURL(url);
  }, []);

  const refreshPdfPreview = useCallback(
    async (targetDoc: PaperDocument, targetAudience: Audience) => {
      if (!isPersisted) return;
      previewAbortRef.current?.abort();
      const controller = new AbortController();
      previewAbortRef.current = controller;
      const seq = ++previewSeqRef.current;

      setPdfLoading(true);
      setPdfError(null);
      try {
        const blob = await previewPaperPdf(
          targetDoc.meta.id,
          {
            revision: targetDoc.meta.revision,
            version_digest: targetDoc.meta.version_digest,
            audience: targetAudience,
            print_profile: targetDoc.meta.print_profile,
          },
          controller.signal
        );
        if (seq !== previewSeqRef.current) return;
        const nextUrl = URL.createObjectURL(blob);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return nextUrl;
        });
        setPdfStale(false);
      } catch (err) {
        if (controller.signal.aborted || seq !== previewSeqRef.current) return;
        setPdfError(err instanceof Error ? err.message : "打印预览生成失败");
      } finally {
        if (seq === previewSeqRef.current) {
          setPdfLoading(false);
        }
      }
    },
    [isPersisted, revokePdfUrl]
  );

  useEffect(() => {
    if (previewMode === "print" && isPersisted && !isDirty) {
      refreshPdfPreview(doc, audience);
    }
  }, [
    previewMode,
    audience,
    isPersisted,
    isDirty,
    doc.meta.revision,
    doc.meta.version_digest,
    refreshPdfPreview,
  ]);

  function handleDocChange(next: PaperDocument) {
    setDoc(next);
    setIsDirty(true);
    setPdfStale(true);
    setStatusError(null);
  }

  function handleProfileChange(profile: PrintProfile) {
    handleDocChange({
      ...doc,
      meta: {
        ...doc.meta,
        print_profile: profile,
      },
    });
  }

  const handleSave = useCallback(async (): Promise<boolean> => {
    if (saving) return false;
    setSaving(true);
    setStatusError(null);
    try {
      const res = isPersisted
        ? await updatePaper(
            doc.meta.id,
            doc,
            doc.meta.revision,
            doc.meta.version_digest
          )
        : await createPaper(doc);
      setDoc(res.document);
      setIssues(res.checks.issues);
      setIsPersisted(true);
      setIsDirty(false);
      setPdfStale(false);
      showToast(`已保存 r${res.document.meta.revision}`);
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.error_code === "revision_conflict" && err.current) {
        setConflictCurrent(err.current);
        setShowConflictDiff(false);
      } else {
        setStatusError(err instanceof Error ? err.message : "保存失败");
      }
      return false;
    } finally {
      setSaving(false);
    }
  }, [doc, isPersisted, saving, showToast]);

  // Ctrl+S / Cmd+S shortcut
  useEffect(() => {
    function handleSaveShortcut(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void handleSave();
      }
    }
    window.addEventListener("keydown", handleSaveShortcut);
    return () => window.removeEventListener("keydown", handleSaveShortcut);
  }, [handleSave]);

  function runWithDirtyGuard(action: () => void) {
    if (isDirty) {
      setPendingAction(() => action);
    } else {
      action();
    }
  }

  async function handleOpenPaper(paperId: string) {
    setShowDraftMenu(false);
    runWithDirtyGuard(async () => {
      try {
        const res = await getPaper(paperId);
        setDoc(res.document);
        setIssues(res.checks.issues);
        setIsPersisted(true);
        setIsDirty(false);
        setPdfStale(false);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
        setStatusError(null);
        showToast(`已打开「${res.document.meta.title}」`);
      } catch (err) {
        setStatusError(err instanceof Error ? err.message : "打开草稿失败");
      }
    });
  }

  async function handleToggleDraftMenu() {
    setShowRevisionMenu(false);
    if (!showDraftMenu) {
      try {
        const list = await listPapers();
        setPaperList(list);
      } catch {
        setPaperList([]);
      }
    }
    setShowDraftMenu((v) => !v);
  }

  async function handleToggleRevisionMenu() {
    setShowDraftMenu(false);
    if (!isPersisted) return;
    if (!showRevisionMenu) {
      try {
        const list = await listRevisions(doc.meta.id);
        setRevisions(list);
      } catch {
        setRevisions([]);
      }
    }
    setShowRevisionMenu((v) => !v);
  }

  async function handleRestoreRevision(rev: RevisionInfo) {
    setShowRevisionMenu(false);
    runWithDirtyGuard(async () => {
      try {
        const res = await restoreRevision(doc.meta.id, {
          target_revision: rev.revision,
          target_digest: rev.version_digest,
          expected_revision: doc.meta.revision,
          expected_digest: doc.meta.version_digest,
        });
        setDoc(res.document);
        setIssues(res.checks.issues);
        setIsPersisted(true);
        setIsDirty(false);
        setPdfStale(false);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
        showToast(`已恢复到 r${rev.revision}（当前 r${res.document.meta.revision}）`);
      } catch (err) {
        if (err instanceof ApiError && err.error_code === "revision_conflict" && err.current) {
          setConflictCurrent(err.current);
          setShowConflictDiff(false);
        } else {
          setStatusError(err instanceof Error ? err.message : "恢复版本失败");
        }
      }
    });
  }

  async function handleSaveAsCopy() {
    if (!conflictCurrent) return;
    const copyDoc: PaperDocument = {
      ...doc,
      meta: {
        ...doc.meta,
        id: `${doc.meta.id}_copy_${Date.now().toString(36)}`,
        title: `${doc.meta.title}（副本）`,
      },
    };
    try {
      const res = await createPaper(copyDoc);
      setDoc(res.document);
      setIssues(res.checks.issues);
      setIsPersisted(true);
      setIsDirty(false);
      setPdfStale(false);
      setPdfUrl((prev) => {
        revokePdfUrl(prev);
        return null;
      });
      setConflictCurrent(null);
      setStatusError(null);
      showToast("已另存为新副本");
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "另存副本失败");
    }
  }

  async function handleExport(format: ExportFormat, skipInvalid = false) {
    if (!isPersisted || isDirty) return;
    setExporting(format);
    setStatusError(null);
    try {
      const { blob, filename } = await exportPaper(doc.meta.id, {
        revision: doc.meta.revision,
        version_digest: doc.meta.version_digest,
        audience,
        print_profile: doc.meta.print_profile,
        format,
        skip_invalid: skipInvalid,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setPreflightModal(null);
      showToast(`已导出 ${format === "word" ? "Word" : "PDF"}：${filename}`);
    } catch (err) {
      if (err instanceof ApiError && err.error_code === "export_confirmation_required" && err.preflight) {
        setPreflightModal({
          format,
          preflight: err.preflight,
          message: err.message,
        });
      } else {
        setStatusError(err instanceof Error ? err.message : "导出失败");
      }
    } finally {
      setExporting(null);
    }
  }

  const totalQuestions = doc.sections.reduce(
    (sum, s) => sum + s.groups.reduce((gs, g) => gs + g.questions.length, 0),
    0
  );

  const hasKnownSubject = SUBJECT_OPTIONS.some((s) => s.value === doc.meta.subject_id);

  return (
    <div className="app-shell">
      {/* 顶栏 */}
      <header className="topbar">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">P</span>
          TutorOS Paper
        </span>

        <div className="topbar-group" ref={menuContainerRef} style={{ position: "relative" }}>
          <button type="button" className="btn btn-sm" onClick={handleToggleDraftMenu}>
            打开草稿 ▾
          </button>
          {showDraftMenu && (
            <div className="popover-menu">
              {paperList.length === 0 ? (
                <div className="muted" style={{ padding: 10 }}>
                  暂无已保存草稿
                </div>
              ) : (
                paperList.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className={`popover-item ${p.id === doc.meta.id && isPersisted ? "active" : ""}`}
                    onClick={() => handleOpenPaper(p.id)}
                  >
                    <span className="popover-item-title">{p.title || p.id}</span>
                    <span className="muted">r{p.revision}</span>
                  </button>
                ))
              )}
            </div>
          )}

          {isPersisted && (
            <div style={{ position: "relative" }}>
              <button type="button" className="btn btn-sm" onClick={handleToggleRevisionMenu}>
                历史 ▾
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
                          版本 r{rev.revision}
                          {rev.revision === doc.meta.revision ? "（当前）" : ""}
                        </span>
                        <span className="muted">
                          {rev.updated_at ? rev.updated_at.slice(11, 16) : ""}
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
                setDoc(createEmptyDraft(doc.meta.subject_id));
                setIsPersisted(false);
                setIsDirty(false);
                setIssues([]);
                setPdfStale(false);
                setPdfUrl((prev) => {
                  revokePdfUrl(prev);
                  return null;
                });
              })
            }
          >
            新建
          </button>
        </div>

        <select
          className="select"
          aria-label="学科"
          value={doc.meta.subject_id}
          onChange={(e) =>
            handleDocChange({
              ...doc,
              meta: { ...doc.meta, subject_id: e.target.value },
            })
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

        <input
          className="title-input"
          aria-label="卷名"
          value={doc.meta.title}
          placeholder="输入试卷名称"
          onChange={(e) =>
            handleDocChange({
              ...doc,
              meta: { ...doc.meta, title: e.target.value },
            })
          }
        />

        <div className="topbar-spacer" />

        <div className="topbar-group">
          {statusError && <span className="badge badge-error">{statusError}</span>}
          {toastMsg && !statusError && <span className="badge badge-saved">{toastMsg}</span>}

          <span className={`badge ${isDirty || !isPersisted ? "badge-dirty" : "badge-saved"}`}>
            {isDirty || !isPersisted ? "未保存" : `已保存 r${doc.meta.revision}`}
          </span>

          <button
            type="button"
            className="btn btn-primary"
            disabled={saving}
            title="快捷键 Ctrl+S"
            onClick={() => void handleSave()}
          >
            {saving ? "保存中..." : "保存"}
          </button>
        </div>
      </header>

      {/* 窄屏切换 */}
      <div className="mobile-tabs">
        <button
          type="button"
          className={`btn btn-sm ${mobilePane === "edit" ? "btn-primary" : ""}`}
          onClick={() => setMobilePane("edit")}
        >
          编辑 ({totalQuestions} 题)
        </button>
        <button
          type="button"
          className={`btn btn-sm ${mobilePane === "preview" ? "btn-primary" : ""}`}
          onClick={() => setMobilePane("preview")}
        >
          预览
        </button>
      </div>

      {/* 主工作区 */}
      <main className="workspace-main">
        <section
          className={`pane pane-left ${mobilePane !== "edit" ? "pane-hidden-mobile" : ""}`}
        >
          <div className="pane-scroll">
            <PasteImport
              subjectId={doc.meta.subject_id}
              preset={doc.meta.print_profile.preset}
              showBindingLine={doc.meta.print_profile.show_binding_line}
              onSelectSubject={(subj) => {
                if (doc.sections.length === 0 && !isPersisted) {
                  setDoc((prev) => ({
                    ...prev,
                    meta: { ...prev.meta, subject_id: subj },
                  }));
                }
              }}
              onConfirmImport={(imported, importedIssues) => {
                runWithDirtyGuard(() => {
                  setDoc({
                    ...imported,
                    meta: {
                      ...imported.meta,
                      id: isPersisted ? doc.meta.id : imported.meta.id,
                      revision: isPersisted ? doc.meta.revision : 1,
                      version_digest: isPersisted
                        ? doc.meta.version_digest
                        : imported.meta.version_digest,
                    },
                  });
                  setIssues(importedIssues);
                  setIsDirty(true);
                  setPdfStale(true);
                  showToast("已导入到工作区，请检查后保存");
                });
              }}
            />

            <Editor
              doc={doc}
              issues={issues}
              highlightedId={highlightedId}
              onHighlight={setHighlightedId}
              onChange={handleDocChange}
            />
          </div>
        </section>

        <section
          className={`pane pane-right ${mobilePane !== "preview" ? "pane-hidden-mobile" : ""}`}
        >
          <Preview
            doc={doc}
            isDirty={isDirty}
            audience={audience}
            onAudienceChange={setAudience}
            mode={previewMode}
            onModeChange={setPreviewMode}
            onProfileChange={handleProfileChange}
            onSaveAndRefreshPdf={() => void handleSave()}
            saving={saving}
            pdfUrl={pdfUrl}
            pdfLoading={pdfLoading}
            pdfError={pdfError}
            pdfStale={pdfStale}
          />
        </section>
      </main>

      {/* 底栏 */}
      <ExportBar
        audience={audience}
        preset={doc.meta.print_profile.preset}
        revision={doc.meta.revision}
        disabled={!isPersisted || isDirty || pdfStale}
        exporting={exporting}
        onExport={(fmt) => handleExport(fmt, false)}
      />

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
                    act();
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
            <div className="modal-header">保存冲突（409 版本已更新）</div>
            <div className="modal-body">
              <p style={{ marginTop: 0 }}>
                服务器上的试卷已更新至 <strong>r{conflictCurrent.meta.revision}</strong>
                ，你的本地编辑已保留，请选择处理方式：
              </p>
              {showConflictDiff && (
                <div className="conflict-diff-box">
                  <div>本地卷名：{doc.meta.title}（r{doc.meta.revision}）</div>
                  <div>最新卷名：{conflictCurrent.meta.title}（r{conflictCurrent.meta.revision}）</div>
                  <div>最新更新时间：{conflictCurrent.meta.updated_at}</div>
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
                  setDoc(latest);
                  setIsPersisted(true);
                  setIsDirty(false);
                  setPdfStale(false);
                  setPdfUrl((prev) => {
                    revokePdfUrl(prev);
                    return null;
                  });
                  setConflictCurrent(null);
                  try {
                    const refreshed = await getPaper(latest.meta.id);
                    setDoc(refreshed.document);
                    setIssues(refreshed.checks.issues);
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
                  {preflightModal.preflight.skipped.map((item, idx) => (
                    <li key={idx}>
                      [{item.scope}]{" "}
                      {item.original_numbers.length > 0
                        ? `原第 ${item.original_numbers.join("、")} 题`
                        : item.entity_id}
                      ：{item.reasons.join("；")}
                    </li>
                  ))}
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
                onClick={() => handleExport(preflightModal.format, true)}
              >
                确认跳过并导出
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
