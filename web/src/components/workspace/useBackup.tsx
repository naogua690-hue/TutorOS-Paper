import { useRef } from "react";
import type { PaperDocument } from "../../../../contracts/types";
import { exportPaperBundle, importPaperBundle } from "../../api";
import { getLocalAsset, getLocalPaper, saveImportedPaper } from "../../localStore";
import { saveOrShareFile } from "../../nativeExport";
import type { usePaperHistory } from "./usePaperHistory";
import type { useSession } from "./useSession";
import type { useLibrary } from "./useLibrary";

export function useBackup(
  paperHistory: ReturnType<typeof usePaperHistory>,
  session: ReturnType<typeof useSession>,
  library: ReturnType<typeof useLibrary>,
) {
  const {
    doc, isDirty, isPersisted, setIsPersisted,
  } = paperHistory;
  const {
    loadDocument, runtimeMode, setStatusError, setToastMsg,
  } = session;
  const {
    ensureUniqueLocalPaperId, refreshPaperList,
  } = library;

  const bundleInputRef = useRef<HTMLInputElement | null>(null);

  const handleExportBundle = async () => {
    if (!isPersisted || isDirty) {
      setToastMsg("请先保存当前试卷再导出整卷备份文件");
      return;
    }
    try {
      if (runtimeMode === "offline") {
        const { buildPaperBundle, collectReferencedAssetIds } = await import(
          "../../../../packages/paper-core/src/bundle"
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
        const { parsePaperBundle } = await import("../../../../packages/paper-core/src/bundle");
        if (file.size > 100 * 1024 * 1024) throw new Error("备份超过 100 MB");
        const bytes = new Uint8Array(await file.arrayBuffer());
        const parsed = await parsePaperBundle(bytes);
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
        const saved = await saveImportedPaper(docToSave, parsed.assets);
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

  return {
    bundleInputRef, handleExportBundle, handleImportBundle,
  };
}
