import { useCallback, useEffect, useState } from "react";
import type { PaperDocument, RevisionInfo } from "../../../../contracts/types";
import { ApiError, createPaper, getPaper, listPapers, listRevisions, restoreRevision } from "../../api";
import { createEmptyDraft, generateEntityId } from "../../../../packages/paper-core/src/document";
import { deleteLocalPaper, getLocalPaper, listLocalPapers, saveLocalPaper } from "../../localStore";
import type { useSession } from "./useSession";
import type { usePaperHistory } from "./usePaperHistory";
import type { usePreview } from "./usePreview";

export function useLibrary(
  session: ReturnType<typeof useSession>,
  paperHistory: ReturnType<typeof usePaperHistory>,
  preview: ReturnType<typeof usePreview>,
) {
  const {
    loadDocument, paperList, runWithDirtyGuard, runtimeChecked, runtimeMode, setConflictCurrent,
    setMobilePane, setPaperList, setPdfUrl, setPendingAction, setRevisions, setShowConflictDiff,
    setShowDraftMenu, setShowRevisionMenu, setStatusError, showDraftMenu, showRevisionMenu,
    showToast,
  } = session;
  const {
    doc, isPersisted, setIsPersisted,
  } = paperHistory;
  const {
    revokePdfUrl,
  } = preview;

  async function handleOpenPaper(paperId: string) {
    setShowDraftMenu(false);
    runWithDirtyGuard(async () => {
      try {
        if (runtimeMode === "offline") {
          const local = await getLocalPaper(paperId);
          if (!local) {
            throw new Error("未找到本地离线草稿");
          }
          loadDocument(local.document as unknown as PaperDocument, []);
          setIsPersisted(true);
          setPdfUrl((prev) => {
            revokePdfUrl(prev);
            return null;
          });
          setStatusError(null);
          showToast(`已打开「${local.title}」`);
          return;
        }
        const res = await getPaper(paperId);
        loadDocument(res.document, res.checks.issues);
        setIsPersisted(true);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
        setStatusError(null);
        showToast(`已打开「${res.document.meta.title}」`);
      } catch (err) {
        setStatusError(err instanceof Error ? err.message : "打开试卷失败");
      }
    });
  }

  const refreshPaperList = useCallback(async () => {
    try {
      if (runtimeMode === "offline") {
        const locals = await listLocalPapers();
        setPaperList(
          locals.map((item) => ({
            id: item.id,
            title: item.title,
            subject_id: item.subject_id,
            updated_at: item.updated_at,
            revision: item.revision,
          }))
        );
      } else {
        setPaperList(await listPapers());
      }
    } catch {
      setPaperList([]);
    }
  }, [runtimeMode]);

  useEffect(() => {
    if (!runtimeChecked) return;
    void refreshPaperList();
  }, [runtimeChecked, refreshPaperList]);

  async function handleToggleDraftMenu() {
    setShowRevisionMenu(false);
    if (!showDraftMenu) {
      await refreshPaperList();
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
    runWithDirtyGuard(async (saved = doc) => {
      try {
        const res = await restoreRevision(saved.meta.id, {
          target_revision: rev.revision,
          target_digest: rev.version_digest,
          expected_revision: saved.meta.revision,
          expected_digest: saved.meta.version_digest,
        });
        loadDocument(res.document, res.checks.issues);
        setIsPersisted(true);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
        showToast("已恢复所选历史稿");
      } catch (err) {
        if (err instanceof ApiError && err.error_code === "revision_conflict" && err.current) {
          setPendingAction(null);
          setConflictCurrent(err.current);
          setShowConflictDiff(false);
        } else {
          setStatusError(err instanceof Error ? err.message : "恢复版本失败");
        }
      }
    });
  }

  const [draftSearch, setDraftSearch] = useState("");
  const [draftSubjectFilter, setDraftSubjectFilter] = useState("all");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const ensureUniqueLocalPaperId = async (): Promise<string> => {
    for (let i = 0; i < 8; i++) {
      const candidate = generateEntityId("paper").slice(0, 64);
      const existing = await getLocalPaper(candidate);
      if (!existing) return candidate;
    }
    return `paper_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`.slice(0, 64);
  };

  const filteredPaperList = paperList
    .slice()
    .sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""))
    .filter((p) => {
      if (draftSubjectFilter !== "all" && p.subject_id !== draftSubjectFilter) {
        return false;
      }
      const q = draftSearch.trim().toLowerCase();
      if (q && !(p.title || p.id).toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

  const handleDuplicatePaper = async (paperId: string) => {
    setShowDraftMenu(false);
    runWithDirtyGuard(async () => {
      try {
        if (runtimeMode === "offline") {
          const source = await getLocalPaper(paperId);
          if (!source) throw new Error("未找到要复制的本地草稿");
          const newId = await ensureUniqueLocalPaperId();
          const clonedDoc: PaperDocument = {
            ...(source.document as unknown as PaperDocument),
            meta: {
              ...source.document.meta,
              id: newId,
              title: `${source.title || "未命名试卷"}（副本）`,
              revision: 1,
              updated_at: new Date().toISOString(),
            },
          };
          const saved = await saveLocalPaper(clonedDoc, 0);
          await refreshPaperList();
          loadDocument(saved.document as unknown as PaperDocument, []);
          setIsPersisted(true);

          setMobilePane("edit");
          setPdfUrl((prev) => {
            revokePdfUrl(prev);
            return null;
          });
          showToast(`已复制并打开「${saved.title}」`);
          return;
        }
        const source = await getPaper(paperId);
        const newId = generateEntityId("paper").slice(0, 64);
        const clonedDoc: PaperDocument = {
          ...source.document,
          meta: {
            ...source.document.meta,
            id: newId,
            title: `${source.document.meta.title || "未命名试卷"}（副本）`,
            revision: 1,
            updated_at: new Date().toISOString(),
          },
        };
        const created = await createPaper(clonedDoc);
        await refreshPaperList();
        loadDocument(created.document, created.checks.issues);
        setIsPersisted(true);

        setMobilePane("edit");
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
        showToast(`已复制并打开「${created.document.meta.title}」`);
      } catch (err) {
        setStatusError(err instanceof Error ? err.message : "复制副本失败");
      }
    });
  };

  const handleConfirmDeletePaper = async (paperId: string) => {
    try {
      await deleteLocalPaper(paperId);
      setConfirmDeleteId(null);
      await refreshPaperList();
      if (isPersisted && doc.meta.id === paperId) {
        loadDocument(createEmptyDraft(doc.meta.subject_id), []);
        setIsPersisted(false);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return null;
        });
      }
      showToast("已删除本地草稿");
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "删除草稿失败");
    }
  };

  return {
    confirmDeleteId, draftSearch, draftSubjectFilter, ensureUniqueLocalPaperId, filteredPaperList,
    handleConfirmDeletePaper, handleDuplicatePaper, handleOpenPaper, handleRestoreRevision,
    handleToggleDraftMenu, handleToggleRevisionMenu, refreshPaperList, setConfirmDeleteId,
    setDraftSearch, setDraftSubjectFilter,
  };
}
