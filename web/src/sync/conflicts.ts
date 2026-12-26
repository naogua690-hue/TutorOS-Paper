import { resolveConflictKeepBoth } from "../../../packages/paper-core/src/sync.ts";
import type { OutboxItem, SyncEnvelope } from "../../../packages/paper-core/src/sync.ts";
import type { PaperDocument } from "../../../packages/paper-core/src/types.ts";
import type { Transfers } from "./assets.ts";
import type { SyncRun } from "./run.ts";

export interface PushOutcome {
  revoked?: string;
  createdCopyIds?: string[];
}

export async function keepBoth(
  run: SyncRun, transfers: Transfers, item: OutboxItem, localDoc: PaperDocument | undefined,
  pushBody: Record<string, unknown>,
): Promise<PushOutcome | undefined> {
  const { storage, counts, conflictCopies, nowIso } = run;
  const { ensureDocumentAssetsDownloaded } = transfers;
  const currentEnv = pushBody.current as SyncEnvelope | undefined;
  const reason =
    typeof pushBody.error === "string" ? pushBody.error : "检测到远端并发修改";

  if (currentEnv && currentEnv.op === "upsert" && currentEnv.document) {
    const remoteDoc = currentEnv.document;
    const dl = await ensureDocumentAssetsDownloaded(remoteDoc);
    if (!dl.ok && dl.revoked) {
      return { revoked: dl.revoked };
    }

    if (localDoc) {
      const resolved = resolveConflictKeepBoth(localDoc, remoteDoc, { now: nowIso });
      await storage.applyRemoteUpsert(resolved.canonicalRemote);
      await storage.ackOutboxItem(item.paper_id, item.revision);
      const savedCopy = await storage.saveLocalPaper(resolved.localCopy, 0);
      conflictCopies.push({
        originalPaperId: item.paper_id,
        conflictCopyId: savedCopy.id,
        conflictCopyTitle: savedCopy.title,
        reason,
      });
      return { createdCopyIds: [savedCopy.id] };
    }

    // Local op was delete while remote edited: preserve remote version so nothing is lost.
    await storage.applyRemoteUpsert(remoteDoc);
    await storage.ackOutboxItem(item.paper_id, item.revision);
    counts.pulledUpserts += 1;
    return {};
  }

  if (currentEnv && currentEnv.op === "delete") {
    await storage.applyRemoteDelete(item.paper_id);
    await storage.ackOutboxItem(item.paper_id, item.revision);
    counts.pulledDeletes += 1;
    if (localDoc) {
      const resolved = resolveConflictKeepBoth(localDoc, localDoc, { now: nowIso });
      const savedCopy = await storage.saveLocalPaper(resolved.localCopy, 0);
      conflictCopies.push({
        originalPaperId: item.paper_id,
        conflictCopyId: savedCopy.id,
        conflictCopyTitle: savedCopy.title,
        reason: `${reason}（远端已删除，已为你保留本地冲突副本）`,
      });
      return { createdCopyIds: [savedCopy.id] };
    }
    return {};
  }
}
