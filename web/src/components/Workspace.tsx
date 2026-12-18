import { useCallback, useEffect, useRef, useState } from "react";
import type {
  Audience,
  CheckIssue,
  ExportFormat,
  PaperDocument,
  PaperListItem,
  PreflightResult,
  PrintProfile,
} from "../../../contracts/types";
import {
  ApiError,
  createPaper,
  exportPaper,
  getPaper,
  listPapers,
  previewPaperPdf,
  updatePaper,
} from "../api";
import { Editor } from "./Editor";
import { ExportBar } from "./ExportBar";
import { PasteImport } from "./PasteImport";
import { Preview } from "./Preview";

function createEmptyDraft(subjectId = "general"): PaperDocument {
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
  const [saving, setSaving] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);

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
  }, [previewMode, audience, isPersisted, isDirty, doc.meta.revision, doc.meta.version_digest, refreshPdfPreview]);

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

  async function handleSave(): Promise<boolean> {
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
  }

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
      } catch (err) {
        setStatusError(err instanceof Error ? err.message : "打开草稿失败");
      }
    });
  }

  async function handleToggleDraftMenu() {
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

  return (
    <div className="app-shell">
      {/* 顶栏 */}
      <header className="topbar">
        <span className="brand">TutorOS Paper</span>

        <div className="topbar-group" style={{ position: "relative" }}>
          <button type="button" className="btn btn-sm" onClick={handleToggleDraftMenu}>
            打开草稿 ▾
          </button>
          {showDraftMenu && (
            <div
              style={{
                position: "absolute",
                top: "100%",
                left: 0,
                marginTop: 4,
                background: "var(--surface)",
                border: "1px solid var(--border-strong)",
                borderRadius: 8,
                boxShadow: "0 8px 24px rgba(16,24,40,0.12)",
                minWidth: 240,
                maxHeight: 280,
                overflowY: "auto",
                zIndex: 50,
                padding: 4,
              }}
            >
              {paperList.length === 0 ? (
                <div className="muted" style={{ padding: 8 }}>
                  暂无已保存草稿
                </div>
              ) : (
                paperList.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className="btn"
                    style={{
                      width: "100%",
                      justifyContent: "space-between",
                      border: "none",
                      marginBottom: 2,
                    }}
                    onClick={() => handleOpenPaper(p.id)}
                  >
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                      {p.title || p.id}
                    </span>
                    <span className="muted">r{p.revision}</span>
                  </button>
                ))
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
          <option value="math">数学</option>
          <option value="english">英语</option>
          <option value="chinese">语文</option>
          <option value="science">科学</option>
          <option value="social">文综</option>
          <option value="general">通用</option>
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

        {statusError && <span className="badge badge-error">{statusError}</span>}

        <span className={`badge ${isDirty || !isPersisted ? "badge-dirty" : "badge-saved"}`}>
          {isDirty || !isPersisted ? "未保存" : `已保存 r${doc.meta.revision}`}
        </span>

        <button
          type="button"
          className="btn btn-primary"
          disabled={saving}
          onClick={handleSave}
        >
          {saving ? "保存中..." : "保存"}
        </button>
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
                <div
                  style={{
                    background: "var(--surface-muted)",
                    padding: 10,
                    borderRadius: 6,
                    fontSize: 12,
                  }}
                >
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
