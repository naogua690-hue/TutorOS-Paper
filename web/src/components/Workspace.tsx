import { audienceNames, formatDraftTime } from "../../../packages/paper-core/src/paperDisplay";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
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
  exportPaperBundle,
  getPaper,
  importPaperBundle,
  listPapers,
  listRevisions,
  previewPaperPdf,
  restoreRevision,
  updatePaper,
  type UnreadyP0Item,
} from "../api";
import { collectSingleQuestionGateIssues } from "../../../packages/paper-core/src/authoring/reconcile";
import { SUBJECT_OPTIONS, getSubjectLabel } from "../constants";
import { canRedo, canUndo, createHistory, pushHistory, redoHistory, undoHistory } from "../../../packages/paper-core/src/history";
import { computeNumbering } from "../../../packages/paper-core/src/numbering";
import { addSection, createEmptyDraft, generateEntityId, updateMeta } from "../../../packages/paper-core/src/document";
import { projectDocumentForAudience } from "../../../packages/paper-core/src/filter";
import { detectRuntimeMode, type RuntimeMode } from "../platform";
import {
  deleteLocalPaper,
  getLocalAsset,
  getLocalPaper,
  getLocalSyncConfig,
  listLocalPapers,
  saveLocalAsset,
  saveLocalPaper,
  type LocalSyncConfig,
} from "../localStore";
import { saveOrShareFile } from "../nativeExport";
import type { SyncRunResult } from "../syncClient";
import { RuntimeModeContext } from "./AssetImage";
import { Editor } from "./Editor";
import { ExportBar } from "./ExportBar";
import { Start } from "./Start";
import { appendPaper } from "../../../packages/paper-core/src/importHints";
import { RegionSpecDialog } from "./RegionSpecDialog";
import "./paper.css"
import { Preview } from "./Preview";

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
};

interface P0BlockItem {
  questionId: string;
  questionNo: number | null;
  code: string;
  message: string;
}

export function Workspace() {
  const [history, setHistory] = useState(() =>
    createHistory({ doc: createEmptyDraft("math"), issues: [] as CheckIssue[] })
  );
  const [clean, setClean] = useState(history.present.doc);
  const [isPersisted, setIsPersisted] = useState(false);
  const { doc: snapshot, issues } = history.present;
  const isDirty = clean !== snapshot;
  // Undo restores content only. Writes must always target the last server revision.
  const identity = (meta: PaperDocument["meta"]) => ({
    id: meta.id, revision: meta.revision, version_digest: meta.version_digest, updated_at: meta.updated_at,
  });
  const doc = isDirty ? updateMeta(snapshot, identity(clean.meta)) : snapshot;
  const numbering = computeNumbering(doc);
  const [documentEpoch, setDocumentEpoch] = useState(0);
  const [outlineOpen, setOutlineOpen] = useState(true);
  const [screen,setScreen]=useState<"home"|"add"|"paste"|"edit">("home")
  const [recovery,setRecovery]=useState<PaperDocument|null>(()=>{
    try{return JSON.parse(sessionStorage.getItem("paper.recovery")||"null")}catch{return null}
  })
  // A reload never writes into the original saved paper. Recovery opens a fresh draft.
  useEffect(()=>{
    function stash(){
      if(!isDirty)return
      try{sessionStorage.setItem("paper.recovery",JSON.stringify(snapshot))}catch{/* leave the normal unsaved warning active */}
    }
    window.addEventListener("pagehide",stash)
    return ()=>window.removeEventListener("pagehide",stash)
  },[snapshot,isDirty])
  const [variant,setVariant]=useState("")
  const [working,setWorking]=useState(false)
  const [showKeys,setShowKeys]=useState(false)
  const [files,setFiles]=useState(false)
  const [mobilePane, setMobilePane] = useState<"outline" | "edit" | "preview">("edit");
  const previewOpen=mobilePane==="preview"
  const isHome=screen==="home"
  const editing=screen==="edit"
  function startBlank(id:string){
    loadDocument(createEmptyDraft(id))
    setIsPersisted(false)
    setPdfUrl(prev=>{revokePdfUrl(prev);return null})
  }
  const [pendingPrint,setPendingPrint]=useState<{run:()=>void} | null>(null)
  const [p0BlockModal, setP0BlockModal] = useState<{
    items: P0BlockItem[];
    actionLabel: string;
    confirmStep: boolean;
    run: (allowUnready: boolean) => void;
  } | null>(null);

  const p0UnreadyItems = useMemo<P0BlockItem[]>(() => {
    const gate = collectSingleQuestionGateIssues(doc as any);
    const out: P0BlockItem[] = [];
    const seen = new Set<string>();
    for (const iss of gate.issues) {
      if (
        iss.severity !== "P0" &&
        iss.kind !== "missing_diagram" &&
        iss.kind !== "missing_table" &&
        iss.kind !== "option_conflict"
      ) {
        continue;
      }
      const qid = iss.questionId || "";
      const key = `${qid}:${iss.kind}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        questionId: qid,
        questionNo: typeof iss.questionNo === "number" ? iss.questionNo : null,
        code: iss.kind,
        message: iss.message,
      });
    }
    for (const ci of issues) {
      const mapped =
        ci.code === "dangling_figure_ref"
          ? "missing_diagram"
          : ci.code === "dangling_table_ref"
            ? "missing_table"
            : ci.code === "option_conflict"
              ? "option_conflict"
              : null;
      if (!mapped) continue;
      const qid = ci.entity_id || "";
      const key = `${qid}:${mapped}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        questionId: qid,
        questionNo: typeof ci.question_no === "number" ? ci.question_no : null,
        code: mapped,
        message: ci.message,
      });
    }
    out.sort((a, b) => (a.questionNo ?? 1e9) - (b.questionNo ?? 1e9));
    return out;
  }, [doc, issues]);

  function beforePrint(run: (allowUnready?: boolean) => void, actionLabel = "导出/打印"){
    if (p0UnreadyItems.length > 0) {
      setP0BlockModal({
        items: p0UnreadyItems,
        actionLabel,
        confirmStep: false,
        run: (allowUnready) => {
          if (doc.unparsed_blocks.length) {
            const hasOnlyConflictUnparsed = doc.unparsed_blocks.every((ub) =>
              Boolean(ub.reason && /冲突选项|选项冲突/.test(ub.reason))
            );
            if (!allowUnready || !hasOnlyConflictUnparsed) {
              setPendingPrint({ run: () => run(allowUnready) });
              return;
            }
          }
          run(allowUnready);
        },
      });
      return;
    }
    if(doc.unparsed_blocks.length)setPendingPrint({run: () => run(false)})
    else run(false)
  }
  const [compactLayout, setCompactLayout] = useState(false);
  // Keep the previous Book on its own layout until the replacement PDF is ready.
  const [pdfCompact, setPdfCompact] = useState(false);
  const [pdfAudience, setPdfAudience] = useState<Audience>("student");
  const [pdfProfileKey, setPdfProfileKey] = useState("");
  const [printing, setPrinting] = useState(false);
  const autoSaveTimerRef = useRef<number | null>(null);
  const failedAutoSaveSnapshotRef = useRef<PaperDocument | null>(null);
  const printCleanupRef = useRef<(() => void) | null>(null);
  const clearAutoSaveTimer = useCallback(() => {
    if (autoSaveTimerRef.current !== null) {
      window.clearTimeout(autoSaveTimerRef.current);
      autoSaveTimerRef.current = null;
    }
  }, []);
  useEffect(() => () => {
    clearAutoSaveTimer();
    printCleanupRef.current?.();
    printCleanupRef.current = null;
  }, [clearAutoSaveTimer]);
  function loadDocument(next: PaperDocument, checks: CheckIssue[] = []) {
    clearAutoSaveTimer();
    failedAutoSaveSnapshotRef.current = null;
    setAutoSaved(false);
    setScreen("edit")
    setShowKeys(false)
    setAudience("student")
    setFiles(false)
    setShowDraftMenu(false)
    setShowRevisionMenu(false)
    setPreviewMode("content")
    setDocumentEpoch(value => value + 1);
    setHistory(createHistory({ doc: next, issues: checks }));
    setClean(next);
    setHighlightedId(null);
    setPendingAction(null);
    setPendingPrint(null);
    setP0BlockModal(null);
    setMobilePane("edit");
    setStatusError(null);
    previewAbortRef.current?.abort();
    setPdfError(null);
    setPdfProfileKey("");
    document.querySelector(".document-scroll")?.scrollTo(0, 0);
  }
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const [paperList, setPaperList] = useState<PaperListItem[]>([]);
  const [showDraftMenu, setShowDraftMenu] = useState(false);
  const [revisions, setRevisions] = useState<RevisionInfo[]>([]);
  const [showRevisionMenu, setShowRevisionMenu] = useState(false);
  const [saving, setSaving] = useState(false);
  const [silentSaving, setSilentSaving] = useState(false);
  const [autoSaved, setAutoSaved] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [deleted, setDeleted] = useState<{doc: PaperDocument; number: number}>();
  useEffect(() => {
    if (!deleted) return;
    if (deleted.doc !== snapshot) { setDeleted(undefined); return; }
    const timer = window.setTimeout(() => setDeleted(undefined), 6500);
    return () => clearTimeout(timer);
  }, [deleted, snapshot]);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const menuContainerRef = useRef<HTMLDivElement | null>(null);

  // Preview state
  const [audience, setAudience] = useState<Audience>("student");
  const [previewMode, setPreviewMode] = useState<"content" | "print">("content");
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const previewSeqRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);

  // Export state
  const [exporting, setExporting] = useState<ExportFormat | null>(null);
  const [preflightModal, setPreflightModal] = useState<{
    format: ExportFormat;
    preflight: PreflightResult;
    message: string;
    allowUnready?: boolean;
  } | null>(null);

  // Dirty guard modal
  const [pendingAction, setPendingAction] = useState<((saved?: PaperDocument) => void) | null>(null);

  // 409 Conflict modal
  const [conflictCurrent, setConflictCurrent] = useState<PaperDocument | null>(null);
  const [showConflictDiff, setShowConflictDiff] = useState(false);

  // Mobile pane switcher

  const [runtimeMode, setRuntimeMode] = useState<RuntimeMode>("desktop");
  const [runtimeChecked, setRuntimeChecked] = useState(false);

  // Optional multi-device sync UI (strictly idle when unconfigured)
  const [showSyncDialog, setShowSyncDialog] = useState(false);
  const [syncConfig, setSyncConfig] = useState<LocalSyncConfig | null>(null);
  const [showRegionDialog, setShowRegionDialog] = useState(false);

  useEffect(() => {
    void detectRuntimeMode().then((mode) => {
      setRuntimeMode(mode);
      setRuntimeChecked(true);
    });
  }, []);

  useEffect(() => {
    void getLocalSyncConfig().then(setSyncConfig).catch(() => setSyncConfig(null));
  }, []);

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
        setFiles(false);setShowDraftMenu(false);
        setShowRevisionMenu(false);
      }
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setFiles(false);setShowDraftMenu(false);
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
    async (targetDoc: PaperDocument, targetAudience: Audience, targetCompact: boolean) => {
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
            compact: targetCompact,
          },
          controller.signal
        );
        if (seq !== previewSeqRef.current) return;
        const nextUrl = URL.createObjectURL(blob);
        setPdfCompact(targetCompact);
        setPdfAudience(targetAudience);
        setPdfProfileKey(`${targetDoc.meta.print_profile.preset}:${targetDoc.meta.print_profile.show_binding_line}`);
        setPdfUrl((prev) => {
          revokePdfUrl(prev);
          return nextUrl;
        });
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
    if (editing && previewOpen && previewMode === "print" && isPersisted && !isDirty) {
      refreshPdfPreview(doc, audience, compactLayout);
    }
  }, [
    editing, previewOpen, previewMode,
    audience,
    compactLayout,
    isPersisted,
    isDirty,
    doc.meta.revision,
    doc.meta.version_digest,
    refreshPdfPreview,
  ]);

  function handleDocChange(next: PaperDocument, checks = issues) {
    failedAutoSaveSnapshotRef.current = null;
    setAutoSaved(false);
    setHistory(prev => pushHistory(prev, { doc: next, issues: checks }));
    setStatusError(null);
    setToastMsg(prev => (prev && prev.startsWith("已整理 ") ? null : prev));
  }

  function jump(id: string) {
    setMobilePane("edit");
    setHighlightedId(id);
    requestAnimationFrame(() => document.getElementById(`entity-${id}`)?.scrollIntoView({ block: "start" }));
  }

  function appendSection() {
    const next = addSection(doc, { title: "选择题" });
    handleDocChange(next);
    jump(next.sections[next.sections.length - 1].id);
  }

  function handleProfileChange(profile: PrintProfile) {
    handleDocChange(updateMeta(doc, { print_profile: profile }));
  }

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

  function runWithDirtyGuard(action: (saved?: PaperDocument) => void) {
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

  async function handleExport(format: ExportFormat, skipInvalid = false, target = doc, allowUnready = false) {
    let resolvedTarget = target;
    if (resolvedTarget === doc && (!isPersisted || isDirty)) {
      const saved = await handleSave({ silent: true });
      if (!saved) return;
      resolvedTarget = saved;
    }
    setExporting(format);
    setStatusError(null);
    try {
      const { blob, filename, warnings } = await exportPaper(resolvedTarget.meta.id, {
        revision: resolvedTarget.meta.revision,
        version_digest: resolvedTarget.meta.version_digest,
        audience,
        print_profile: resolvedTarget.meta.print_profile,
        format,
        skip_invalid: skipInvalid,
        allow_unready: allowUnready,
        compact: compactLayout,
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
      setP0BlockModal(null);
      const warningSuffix = warnings.length > 0 ? `（${warnings[0]}）` : "";
      showToast(`已导出 ${format === "word" ? "Word" : "PDF"}：${filename}${warningSuffix}`);
    } catch (err) {
      if (err instanceof ApiError && err.error_code === "unready_questions_blocked") {
        const mappedItems: P0BlockItem[] = (err.unready_items ?? []).map((u: UnreadyP0Item) => ({
          questionId: u.question_id || "",
          questionNo: typeof u.question_no === "number" ? u.question_no : null,
          code: u.code || u.raw_code || "missing_diagram",
          message: u.message || err.message,
        }));
        setP0BlockModal({
          items: mappedItems.length > 0 ? mappedItems : p0UnreadyItems,
          actionLabel: format === "word" ? "导出 Word" : "导出 PDF",
          confirmStep: false,
          run: (forceDraft) => void handleExport(format, skipInvalid, resolvedTarget, Boolean(forceDraft)),
        });
      } else if (err instanceof ApiError && err.error_code === "export_confirmation_required" && err.preflight) {
        setPreflightModal({
          format,
          preflight: err.preflight,
          message: err.message,
          allowUnready,
        });
      } else if (err instanceof ApiError && err.error_code === "revision_conflict" && err.current) {
        setPreflightModal(null);
        setConflictCurrent(err.current);
        setShowConflictDiff(false);
      } else {
        setStatusError(err instanceof Error ? err.message : "导出失败");
      }
    } finally {
      setExporting(null);
    }
  }

  const totalQuestions = numbering.questionCount;
  const hasKnownSubject = SUBJECT_OPTIONS.some((s) => s.value === doc.meta.subject_id);

  const bundleInputRef = useRef<HTMLInputElement | null>(null);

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

  const handleExportBundle = async () => {
    if (!isPersisted || isDirty) {
      setToastMsg("请先保存当前试卷再导出整卷备份文件");
      return;
    }
    try {
      if (runtimeMode === "offline") {
        const { buildPaperBundle, collectReferencedAssetIds } = await import(
          "../../../packages/paper-core/src/bundle"
        );
        const assets: Record<string, { bytes: Uint8Array; ext: string }> = {};
        const ids = collectReferencedAssetIds(doc as any);
        await Promise.all(
          ids.map(async (id) => {
            const local = await getLocalAsset(id);
            if (local) {
              assets[id] = { bytes: local.bytes, ext: local.ext };
            }
          })
        );
        const zipBytes = buildPaperBundle(doc as any, assets);
        await saveOrShareFile(`${doc.meta.title || "paper"}.paper.zip`, zipBytes, "application/zip");
        setToastMsg("已导出整卷备份文件");
        return;
      }
      const res = await exportPaperBundle(doc.meta.id);
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename;
      a.click();
      URL.revokeObjectURL(url);
      setToastMsg("已导出整卷备份文件");
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "导出整卷备份文件失败");
    }
  };

  const handleImportBundle = async (file: File) => {
    try {
      if (runtimeMode === "offline") {
        const { parsePaperBundle } = await import("../../../packages/paper-core/src/bundle");
        const bytes = new Uint8Array(await file.arrayBuffer());
        const parsed = await parsePaperBundle(bytes);
        await Promise.all(
          Object.entries(parsed.assets).map(([assetId, asset]) =>
            saveLocalAsset(assetId, asset.bytes, asset.ext)
          )
        );
        const incomingId = parsed.document.meta.id;
        const existing = incomingId ? await getLocalPaper(incomingId) : null;
        let docToSave = parsed.document;
        let conflictRenamed = false;
        if (existing) {
          const newId = await ensureUniqueLocalPaperId();
          docToSave = {
            ...parsed.document,
            meta: {
              ...parsed.document.meta,
              id: newId,
              title: `${parsed.document.meta.title || "未命名试卷"}（导入副本）`,
              revision: 1,
              updated_at: new Date().toISOString(),
            },
          };
          conflictRenamed = true;
        }
        const saved = await saveLocalPaper(docToSave, conflictRenamed ? 0 : undefined);
        await refreshPaperList();
        loadDocument(saved.document as unknown as PaperDocument, []);
        setIsPersisted(true);

        setToastMsg(
          conflictRenamed
            ? `这份试卷已存在，已另存为「${saved.title}」`
            : "已导入整卷备份文件"
        );
        return;
      }
      const res = await importPaperBundle(file);
      await refreshPaperList();
      loadDocument(res.document, res.checks);
      setIsPersisted(true);

      setToastMsg("已导入整卷备份文件");
    } catch (err) {
      setStatusError("无法打开整卷备份，请确认是 Paper 导出的完整备份文件。");
    }
  };

  const handleOfflineMobileDocx = async () => {
    try {
      const [{ collectReferencedAssetIds }, { generateMobileDocx }] = await Promise.all([
        import("../../../packages/paper-core/src/bundle"),
        import("../../../packages/paper-core/src/ooxml"),
      ]);
      const assets: Record<string, { bytes: Uint8Array; ext?: string }> = {};
      const missingAssetIds: string[] = [];
      const ids = collectReferencedAssetIds(doc as any);
      await Promise.all(
        ids.map(async (id) => {
          const local = await getLocalAsset(id);
          if (local) {
            assets[id] = { bytes: local.bytes, ext: local.ext };
            return;
          }
          if (runtimeMode === "desktop") {
            try {
              const resp = await fetch(`/api/assets/${encodeURIComponent(id)}`);
              if (resp.ok) {
                const ct = resp.headers.get("content-type") || "";
                const ext = ct.includes("jpeg") ? "jpg" : ct.includes("webp") ? "webp" : "png";
                assets[id] = { bytes: new Uint8Array(await resp.arrayBuffer()), ext };
                return;
              }
            } catch {
              // Record missing asset below
            }
          }
          missingAssetIds.push(id);
        })
      );
      const snapshot = projectDocumentForAudience(doc as any, audience);
      const docxBytes = generateMobileDocx(snapshot, assets);
      await saveOrShareFile(
        `${doc.meta.title || "paper"}-${audienceNames[audience]}.docx`,
        docxBytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
      );
      if (missingAssetIds.length > 0) {
        setToastMsg(
          `已本地离线生成简排 Word (.docx)，注意：${missingAssetIds.length} 张图片尚未下载，未能嵌入（完整印刷排版请用桌面端）`
        );
      } else {
        setToastMsg("已本地离线生成简排 Word (.docx)（完整印刷排版请用桌面端）");
      }
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "离线生成 Word 失败");
    }
  };

  const handleDesktopPrint = async () => {
    if (printing || saving) return;
    setPrinting(true);
    setStatusError(null);
    let tempUrl: string | null = null;
    try {
      let target = doc;
      if (!isPersisted || isDirty) {
        const saved = await handleSave({ silent: true });
        if (!saved) return;
        target = saved;
      }
      const targetProfileKey = `${target.meta.print_profile.preset}:${target.meta.print_profile.show_binding_line}`;
      const canReuse = Boolean(
        pdfUrl &&
        !isDirty &&
        isPersisted &&
        target === doc &&
        pdfCompact === compactLayout &&
        pdfAudience === audience &&
        pdfProfileKey === targetProfileKey
      );
      let printUrl = pdfUrl;
      if (!canReuse || !printUrl) {
        const blob = await previewPaperPdf(target.meta.id, {
          revision: target.meta.revision,
          version_digest: target.meta.version_digest,
          audience,
          print_profile: target.meta.print_profile,
          compact: compactLayout,
        });
        tempUrl = URL.createObjectURL(blob);
        printUrl = tempUrl;
      }

      printCleanupRef.current?.();
      const iframe = document.createElement("iframe");
      iframe.setAttribute("aria-hidden", "true");
      iframe.style.position = "fixed";
      iframe.style.right = "0";
      iframe.style.bottom = "0";
      iframe.style.width = "0";
      iframe.style.height = "0";
      iframe.style.border = "0";
      let cleaned = false;
      const urlToRevoke = tempUrl;
      const cleanup = () => {
        if (cleaned) return;
        cleaned = true;
        window.clearTimeout(fallbackTimer);
        iframe.remove();
        if (urlToRevoke) {
          URL.revokeObjectURL(urlToRevoke);
        }
        if (printCleanupRef.current === cleanup) {
          printCleanupRef.current = null;
        }
      };
      const fallbackTimer = window.setTimeout(cleanup, 60_000);
      printCleanupRef.current = cleanup;
      iframe.onload = () => {
        try {
          const win = iframe.contentWindow;
          if (!win) {
            cleanup();
            setStatusError("无法打开打印对话框，请先下载 PDF 后打印");
            return;
          }
          win.addEventListener("afterprint", cleanup, { once: true });
          win.focus();
          win.print();
        } catch {
          cleanup();
          setStatusError("无法打开打印对话框，请先下载 PDF 后打印");
        }
      };
      iframe.onerror = () => {
        cleanup();
        setStatusError("打印预览加载失败，请稍后重试或下载 PDF 后打印");
      };
      iframe.src = printUrl;
      document.body.appendChild(iframe);
      // Ownership of tempUrl moves to cleanup() once iframe is appended.
      tempUrl = null;
    } catch (err) {
      if (tempUrl) URL.revokeObjectURL(tempUrl);
      setStatusError(err instanceof Error ? err.message : "打印准备失败，请稍后重试或下载 PDF 后打印");
    } finally {
      setPrinting(false);
    }
  };

  const handleOfflinePrintPdf = useCallback(() => {


    setMobilePane("preview");
    setPreviewMode("content");
    void import("../mobilePdf").then((m) => m.triggerOfflinePrintPdf());
  }, []);

  const handleSyncResult = useCallback(
    async (res: SyncRunResult) => {
      if (res.pulledUpserts > 0 || res.pulledDeletes > 0 || res.conflictCopies.length > 0) {
        await refreshPaperList();
        if (runtimeMode === "offline" && isPersisted && !isDirty) {
          const latest = await getLocalPaper(doc.meta.id);
          if (
            latest &&
            (latest.revision !== doc.meta.revision ||
              latest.document.meta.version_digest !== doc.meta.version_digest)
          ) {
            loadDocument(latest.document as unknown as PaperDocument, []);
          }
        }
      }
      if (showSyncDialog) {
        setToastMsg(null);
        setStatusError(null);
      } else if (res.status === "conflict_kept_both") {
        setToastMsg(res.message);
      } else if (res.status === "revoked") {
        setStatusError(res.message);
      }
    },
    [
      doc.meta.id,
      doc.meta.revision,
      doc.meta.version_digest,
      isDirty,
      isPersisted,
      refreshPaperList,
      runtimeMode,
      showSyncDialog,
    ]
  );

  useEffect(() => {
    if (
      !syncConfig ||
      !syncConfig.serverUrl.trim() ||
      !syncConfig.deviceToken.trim() ||
      !syncConfig.autoSyncEnabled ||
      syncConfig.revoked
    ) {
      return;
    }
    const timer = window.setInterval(() => {
      void import("../syncClient").then(async ({ getDefaultSyncClient }) => {
        const client = getDefaultSyncClient();
        const res = await client.syncNow();
        const nextCfg = await client.getConfig();
        setSyncConfig(nextCfg);
        await handleSyncResult(res);
      });
    }, 90_000);
    return () => window.clearInterval(timer);
  }, [syncConfig, handleSyncResult]);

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

      {!editing?<Start paper={screen==="add"?doc:undefined} variant={screen==="add"?variant:""} initial={screen} current={!isHome} subject={doc.meta.subject_id} profile={doc.meta.print_profile}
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
          <Preview compact={pdfCompact}
            doc={doc}
            isDirty={isDirty || !isPersisted}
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
          />
          <ExportBar audience={audience} preset={doc.meta.print_profile.preset}
            disabled={saving} exporting={exporting} printing={printing}
            offlineMode={runtimeMode === "offline"}
            compact={compactLayout}
            onCompactChange={runtimeMode === "offline" ? undefined : setCompactLayout}
            onPrint={runtimeMode === "offline" ? undefined : () => beforePrint(() => void handleDesktopPrint(), "打印试卷")}
            onExport={fmt => beforePrint((allowUnready)=>{
              if(runtimeMode==="offline")return fmt==="word"?void handleOfflineMobileDocx():handleOfflinePrintPdf()
              void handleExport(fmt, false, doc, Boolean(allowUnready))
            }, fmt === "word" ? "导出 Word" : "导出 PDF")} />
        </section>
      </main></>}

      {p0BlockModal && (
        <div className="modal-backdrop">
          <div className="modal modal-p0-block" role="alertdialog" aria-modal="true" aria-label="P0 未就绪导出拦截">
            <div className="modal-header modal-header-p0">
              <span className="p0-red-dot" aria-hidden="true" />
              <span>导出前 P0 阻断：存在 {p0BlockModal.items.length} 处未就绪项</span>
            </div>
            <div className="modal-body">
              <p className="p0-lead">
                当前试卷仍有未就绪题目，已拦截「{p0BlockModal.actionLabel}」。请先补齐题图、表格或修复选项冲突后再正式印发。
              </p>
              <ul className="p0-issue-list">
                {p0BlockModal.items.map((item, idx) => (
                  <li key={`${item.questionId}-${item.code}-${idx}`} className="p0-issue-item">
                    <div className="p0-issue-main">
                      <span className="p0-issue-badge">{P0_REASON_LABELS[item.code] || "P0 未就绪"}</span>
                      <strong className="p0-issue-qno">
                        {item.questionNo !== null ? `第 ${item.questionNo} 题` : "未就绪题"}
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
                    强制导出的文件包含上述未就绪题目（可能缺图/缺表/选项冲突），严禁直接用于正式考试印发，仅限内部核对草稿使用。确认继续吗？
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
                    返回修改 / 定位首题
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
                onClick={() => handleExport(preflightModal.format, true, doc, Boolean(preflightModal.allowUnready))}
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
