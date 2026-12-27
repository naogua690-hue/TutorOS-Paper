import { useCallback, useEffect } from "react";
import type { Audience, PaperDocument } from "../../../../contracts/types";
import { previewPaperPdf } from "../../api";
import { previewIdentity } from "./printIdentity";
import type { usePaperHistory } from "./usePaperHistory";
import type { useSession } from "./useSession";

export function usePreview(
  paperHistory: ReturnType<typeof usePaperHistory>,
  session: ReturnType<typeof useSession>,
) {
  const {
    doc, isDirty, isPersisted,
  } = paperHistory;
  const {
    audience, compactLayout, editing, previewAbortRef, previewMode, previewOpen, previewSeqRef,
    setPdfError, setPdfLoading, setPdfUrl, setPreviewKey,
  } = session;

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
        setPreviewKey(previewIdentity(targetDoc, targetAudience, targetCompact));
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

  return {
    revokePdfUrl,
  };
}
