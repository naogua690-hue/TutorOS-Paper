import type { UnreadyP0Item } from "../../api";
import { useCallback, useEffect, useRef, useState } from "react";
import type {
  Audience, CheckIssue, ExportFormat, PaperDocument, PaperListItem, PreflightResult, PrintProfile,
  RevisionInfo,
} from "../../../../contracts/types";
import { createHistory, pushHistory } from "../../../../packages/paper-core/src/history";
import { addSection, updateMeta } from "../../../../packages/paper-core/src/document";
import { detectRuntimeMode, type RuntimeMode } from "../../platform";
import { getLocalSyncConfig, type LocalSyncConfig } from "../../localStore";
import { type P0BlockItem } from "./printIdentity";
import type { usePaperHistory } from "./usePaperHistory";

export function useSession(
  paperHistory: ReturnType<typeof usePaperHistory>,
) {
  const {
    doc, isDirty, issues, setClean, setHistory,
  } = paperHistory;

  const [documentEpoch, setDocumentEpoch] = useState(0);
  const [outlineOpen, setOutlineOpen] = useState(true);
  const [screen,setScreen]=useState<"home"|"add"|"paste"|"edit">("home")
  const [variant,setVariant]=useState("")
  const [working,setWorking]=useState(false)
  const [showKeys,setShowKeys]=useState(false)
  const [files,setFiles]=useState(false)
  const [mobilePane, setMobilePane] = useState<"outline" | "edit" | "preview">("edit");
  const previewOpen=mobilePane==="preview"
  const isHome=screen==="home"
  const editing=screen==="edit"
  const [pendingPrint,setPendingPrint]=useState<{run:()=>void} | null>(null)
  const [p0BlockModal, setP0BlockModal] = useState<{
    items: P0BlockItem[];
    actionLabel: string;
    confirmStep: boolean;
    run: (allowUnready: boolean) => void;
  } | null>(null);

  const [compactLayout, setCompactLayout] = useState(false);
  // Keep the previous Book on its own layout until the replacement PDF is ready.
  const [previewKey, setPreviewKey] = useState("");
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
    acknowledged?: UnreadyP0Item[];
    print?: boolean;
    target: PaperDocument;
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

  function runWithDirtyGuard(action: (saved?: PaperDocument) => void) {
    if (isDirty) {
      setPendingAction(() => action);
    } else {
      action();
    }
  }

  return {
    appendSection, audience, autoSaveTimerRef, autoSaved, clearAutoSaveTimer, compactLayout,
    conflictCurrent, documentEpoch, editing, exporting, failedAutoSaveSnapshotRef, files,
    handleDocChange, handleProfileChange, highlightedId, isHome, jump, loadDocument,
    menuContainerRef, mobilePane, outlineOpen, p0BlockModal, paperList, pdfError, pdfLoading,
    pdfUrl, pendingAction, pendingPrint, preflightModal, previewAbortRef, previewKey, previewMode,
    previewOpen, previewSeqRef, printCleanupRef, printing, revisions, runWithDirtyGuard,
    runtimeChecked, runtimeMode, saving, screen, setAudience, setAutoSaved, setCompactLayout,
    setConflictCurrent, setDocumentEpoch, setExporting, setFiles, setMobilePane, setOutlineOpen,
    setP0BlockModal, setPaperList, setPdfError, setPdfLoading, setPdfUrl, setPendingAction,
    setPendingPrint, setPreflightModal, setPreviewKey, setPreviewMode, setPrinting, setRevisions,
    setSaving, setScreen, setShowConflictDiff, setShowDraftMenu, setShowKeys, setShowRegionDialog,
    setShowRevisionMenu, setShowSyncDialog, setSilentSaving, setStatusError, setSyncConfig,
    setToastMsg, setVariant, setWorking, showConflictDiff, showDraftMenu, showKeys,
    showRegionDialog, showRevisionMenu, showSyncDialog, showToast, silentSaving, statusError,
    syncConfig, toastMsg, variant, working,
  };
}
