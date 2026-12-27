import { audienceNames } from "../../../../packages/paper-core/src/paperDisplay";
import { useMemo } from "react";
import type { ExportFormat } from "../../../../contracts/types";
import { ApiError, exportPaper, preflightPaper, type UnreadyP0Item } from "../../api";
import { collectSingleQuestionGateIssues } from "../../../../packages/paper-core/src/authoring/reconcile";
import { hasTeacherSection, projectDocumentForAudience } from "../../../../packages/paper-core/src/filter";
import { saveOrShareFile } from "../../nativeExport";
import { type P0BlockItem } from "./printIdentity";
import type { usePaperHistory } from "./usePaperHistory";
import type { useSession } from "./useSession";
import type { useSave } from "./useSave";

function combineBlockers(server: UnreadyP0Item[], local: P0BlockItem[]) {
  const items = server.map((u): P0BlockItem => {
    const paper = u.scope === "paper" || u.code === "declared_total_score_mismatch";
    return {
      paper, questionId: paper ? "" : u.question_id,
      questionNo: paper ? null : u.question_no ?? null,
      code: u.code, message: u.message,
    };
  });
  return items.concat(local.filter(l => !items.some(i => i.questionId === l.questionId && i.code === l.code)));
}

export function usePrint(
  paperHistory: ReturnType<typeof usePaperHistory>,
  session: ReturnType<typeof useSession>,
  save: ReturnType<typeof useSave>,
) {
  const {
    doc, isDirty, isPersisted, issues,
  } = paperHistory;
  const {
    runtimeMode, audience, compactLayout, printCleanupRef, setConflictCurrent, setExporting, setMobilePane,
    setP0BlockModal, setPendingPrint, setPreflightModal, setPreviewMode, setPrinting,
    setShowConflictDiff, setStatusError, setToastMsg, showToast,
  } = session;
  const {
    handleSave,
  } = save;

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
    if (runtimeMode === "offline") for (const ci of issues) {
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
  }, [doc, issues, runtimeMode]);

  function beforePrint(run: (allowUnready?: boolean) => void, actionLabel = "导出/打印"){
    if (hasTeacherSection(doc)) {
      setStatusError("参考答案区或听力稿混入题目，请先分卷再导出。");
      return;
    }
    if (runtimeMode === "offline" && p0UnreadyItems.length > 0) {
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
  async function handleExport(format: ExportFormat, skipInvalid = false, target = doc, acknowledged?: UnreadyP0Item[], print = false) {
    let resolvedTarget = target;
    if (resolvedTarget === doc && (!isPersisted || isDirty)) {
      const saved = await handleSave({ silent: true });
      if (!saved) return;
      resolvedTarget = saved;
    }
    setExporting(format);
    setStatusError(null);
    function confirmDraft(blockers: UnreadyP0Item[]) {
      const items = combineBlockers(blockers, p0UnreadyItems);
      if (!items.length) return false;
      setPreflightModal(null);
      setP0BlockModal({
        items,
        actionLabel: print ? "打印试卷" : format === "word" ? "导出 Word" : "导出 PDF",
        confirmStep: false,
        run: (forceDraft) => {
          if (forceDraft) void handleExport(format, skipInvalid, resolvedTarget, blockers, print);
        },
      });
      return true;
    }
    try {
      if (!acknowledged) {
        const {id, revision, version_digest} = resolvedTarget.meta;
        const plan = await preflightPaper(id, revision, version_digest);
        if (confirmDraft(plan.unready_items)) return;
      }
      const { blob, filename, warnings } = await exportPaper(resolvedTarget.meta.id, {
        revision: resolvedTarget.meta.revision,
        version_digest: resolvedTarget.meta.version_digest,
        audience,
        print_profile: resolvedTarget.meta.print_profile,
        format,
        skip_invalid: skipInvalid,
        allow_unready: Boolean(acknowledged?.length),
        acknowledged_unready: acknowledged,
        compact: compactLayout,
      });
      if (print) {
        setPreflightModal(null);
        await printConfirmedPdf(blob);
        return;
      }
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
        if (!confirmDraft(err.unready_items ?? [])) setStatusError(err.message);
      } else if (err instanceof ApiError && err.error_code === "export_confirmation_required" && err.preflight) {
        setPreflightModal({
          format,
          print, target: resolvedTarget,
          preflight: err.preflight,
          message: err.message,
          acknowledged,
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

  const handleOfflineMobileDocx = async () => {
    try {
      const { generateMobileDocx } = await import("../../../../packages/paper-core/src/ooxml");
      const { loadPrintImages } = await import("../../mobilePdf");
      const snapshot = projectDocumentForAudience(doc as any, audience);
      const assets = await loadPrintImages(snapshot);
      const docxBytes = generateMobileDocx(snapshot, assets);
      await saveOrShareFile(
        `${doc.meta.title || "paper"}-${audienceNames[audience]}.docx`,
        docxBytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
      );
      setToastMsg("已本地离线生成简排 Word (.docx)（完整印刷排版请用桌面端）");
    } catch (err) {
      setStatusError(err instanceof Error ? err.message : "离线生成 Word 失败");
    }
  };

  // Always request the locked export. Preview may omit invalid questions.
  const printConfirmedPdf = async (blob: Blob) => {
    setPrinting(true);
    let tempUrl: string | null = null;
    try {
      const printUrl = URL.createObjectURL(blob);
      tempUrl = printUrl;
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

  const handleOfflinePrintPdf = () => {
    setMobilePane("preview");
    setPreviewMode("content");
    const snapshot = projectDocumentForAudience(doc as any, audience);
    void import("../../mobilePdf").then(m => m.triggerOfflinePrintPdf(snapshot))
      .catch(err => setStatusError(err instanceof Error ? err.message : "请等待题图加载后重试"));
  };

  return {
    beforePrint, handleExport, handleOfflineMobileDocx, handleOfflinePrintPdf,
  };
}
