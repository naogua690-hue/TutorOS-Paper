import { useCallback, useEffect } from "react";
import type { CheckIssue, PaperDocument } from "../../../../contracts/types";
import { ApiError, createPaper, updatePaper } from "../../api";
import { redoHistory, undoHistory } from "../../../../packages/paper-core/src/history";
import { saveLocalPaper } from "../../localStore";
import type { useSession } from "./useSession";
import type { usePaperHistory } from "./usePaperHistory";
import type { usePreview } from "./usePreview";

export function useSave(
  session: ReturnType<typeof useSession>,
  paperHistory: ReturnType<typeof usePaperHistory>,
  preview: ReturnType<typeof usePreview>,
) {
  const {
    autoSaveTimerRef, clearAutoSaveTimer, conflictCurrent, editing, failedAutoSaveSnapshotRef,
    loadDocument, p0BlockModal, pendingAction, pendingPrint, runtimeChecked, runtimeMode, saving,
    setAutoSaved, setConflictCurrent, setPdfUrl, setPendingAction, setSaving, setShowConflictDiff,
    setSilentSaving, setStatusError, setToastMsg, showToast,
  } = session;
  const {
    doc, isDirty, isPersisted, numbering, setClean, setHistory, setIsPersisted, snapshot,
  } = paperHistory;
  const {
    revokePdfUrl,
  } = preview;

  const handleSave = useCallback(async (opts?: { silent?: boolean }): Promise<PaperDocument | null> => {
    clearAutoSaveTimer();
    if (saving) return null;
    const silent = Boolean(opts?.silent);
    setSaving(true);
    setSilentSaving(silent);
    setStatusError(null);
    try {
      if (runtimeMode === "offline") {
        const savedRecord = await saveLocalPaper(doc as any, doc.meta.revision);
        const savedDoc = savedRecord.document as unknown as PaperDocument;
        failedAutoSaveSnapshotRef.current = null;
        setHistory(prev => {
          const saved = { doc: savedDoc, issues: [] as CheckIssue[] };
          return prev.present.doc === snapshot
            ? { ...prev, present: saved }
            : { ...prev, past: prev.past.map(item => item.doc === snapshot ? saved : item) };
        });
        setClean(savedDoc);
        setIsPersisted(true);
        setAutoSaved(silent);
        if (!silent) setToastMsg("已保存到本地离线草稿");
        return savedDoc;
      }
      const res = isPersisted
        ? await updatePaper(
            doc.meta.id,
            doc,
            doc.meta.revision,
            doc.meta.version_digest
          )
        : await createPaper(doc);
      failedAutoSaveSnapshotRef.current = null;
      // A pending image may have finished while the save was in flight.
      setHistory(prev => {
        const saved = { doc: res.document, issues: res.checks.issues };
        return prev.present.doc === snapshot
          ? { ...prev, present: saved }
          : { ...prev, past: prev.past.map(item => item.doc === snapshot ? saved : item) };
      });
      setClean(res.document);
      setIsPersisted(true);
      setAutoSaved(silent);
      if (!silent) setToastMsg(null);
      return res.document;
    } catch (err) {
      if (silent) failedAutoSaveSnapshotRef.current = snapshot;
      if (err instanceof ApiError && err.error_code === "revision_conflict" && err.current) {
        setPendingAction(null);
        setConflictCurrent(err.current);
        setShowConflictDiff(false);
      } else {
        setStatusError(err instanceof Error ? err.message : "保存失败");
      }
      return null;
    } finally {
      setSaving(false);
      setSilentSaving(false);
    }
  }, [clearAutoSaveTimer, doc, snapshot, isPersisted, saving, runtimeMode]);

  // Gentle debounced autosave while editing (silent, paused on conflict/modals/error on same snapshot)
  useEffect(() => {
    if (!editing || !isDirty || saving || conflictCurrent || pendingAction || pendingPrint || p0BlockModal || !runtimeChecked) {
      return;
    }
    if (failedAutoSaveSnapshotRef.current === snapshot) {
      return;
    }
    const hasValidEdit =
      isPersisted ||
      doc.meta.title.trim().length > 0 ||
      numbering.questionCount > 0 ||
      doc.sections.length > 0;
    if (!hasValidEdit) {
      return;
    }
    clearAutoSaveTimer();
    autoSaveTimerRef.current = window.setTimeout(() => {
      autoSaveTimerRef.current = null;
      void handleSave({ silent: true });
    }, 1600);
    return clearAutoSaveTimer;
  }, [
    editing,
    isDirty,
    saving,
    conflictCurrent,
    pendingAction,
    pendingPrint,
    p0BlockModal,
    runtimeChecked,
    isPersisted,
    snapshot,
    doc.meta.title,
    doc.sections.length,
    numbering.questionCount,
    clearAutoSaveTimer,
    handleSave,
  ]);

  // Ctrl+S / Cmd+S shortcut
  useEffect(() => {
    function handleSaveShortcut(e: KeyboardEvent) {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.isComposing) return;
      const key = e.key.toLowerCase();
      if (key === "s") e.preventDefault();
      if (!editing || saving || document.querySelector(".modal-backdrop, dialog[open]")) return;
      if (key === "s") return void handleSave();
      if (key !== "z" && key !== "y") return;
      if (e.target instanceof HTMLElement && (e.target.isContentEditable ||
          e.target.closest("textarea, input:not([type=checkbox]):not([type=file])"))) return;
      e.preventDefault();
      setHistory(prev => key === "y" || e.shiftKey ? redoHistory(prev) : undoHistory(prev));
    }
    window.addEventListener("keydown", handleSaveShortcut);
    return () => window.removeEventListener("keydown", handleSaveShortcut);
  }, [handleSave, saving,editing]);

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
      loadDocument(res.document, res.checks.issues);
      setIsPersisted(true);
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

  return {
    handleSave, handleSaveAsCopy,
  };
}
