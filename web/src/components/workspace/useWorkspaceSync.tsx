import { useCallback, useEffect } from "react";
import type { PaperDocument } from "../../../../contracts/types";
import { getLocalPaper } from "../../localStore";
import type { SyncRunResult } from "../../syncClient";
import type { useLibrary } from "./useLibrary";
import type { useSession } from "./useSession";
import type { usePaperHistory } from "./usePaperHistory";

export function useWorkspaceSync(
  library: ReturnType<typeof useLibrary>,
  session: ReturnType<typeof useSession>,
  paperHistory: ReturnType<typeof usePaperHistory>,
) {
  const {
    refreshPaperList,
  } = library;
  const {
    loadDocument, runtimeMode, setStatusError, setSyncConfig, setToastMsg, showSyncDialog,
    syncConfig,
  } = session;
  const {
    doc, isDirty, isPersisted,
  } = paperHistory;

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
      void import("../../syncClient").then(async ({ getDefaultSyncClient }) => {
        const client = getDefaultSyncClient();
        const res = await client.syncNow();
        const nextCfg = await client.getConfig();
        setSyncConfig(nextCfg);
        await handleSyncResult(res);
      });
    }, 90_000);
    return () => window.clearInterval(timer);
  }, [syncConfig, handleSyncResult]);

  return {
    handleSyncResult,
  };
}
