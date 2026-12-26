import { createOfflineOutbox, createSyncEnvelope, listReadyOutboxItems } from "../../../packages/paper-core/src/sync.ts";
import type { OutboxItem, SyncEnvelope } from "../../../packages/paper-core/src/sync.ts";
import type { PaperDocument } from "../../../packages/paper-core/src/types.ts";
import type { Transfers } from "./assets.ts";
import { keepBoth } from "./conflicts.ts";
import type { PushOutcome } from "./conflicts.ts";
import type { SyncRun } from "./run.ts";
import { parseJsonSafe } from "./transport.ts";

export async function pushChanges(run: SyncRun, transfers: Transfers, force?: boolean) {
  const { storage, fetchWithTimeout, serverUrl, authHeaders, counts, errors, nowMs, makeRevokedResult } = run;
  const { ensureDocumentAssetsUploaded, flushUploadedAssets } = transfers;
  const pushSingleOutboxItem = async (
    item: OutboxItem,
    allowConflictResolution: boolean
  ): Promise<PushOutcome> => {
    let localDoc: PaperDocument | undefined;
    let envelope: SyncEnvelope;

    if (item.op === "upsert") {
      const localPaper = await storage.getPaper(item.paper_id);
      if (!localPaper) {
        // Local document was removed without a delete tombstone; ack stale upsert.
        await storage.ackOutboxItem(item.paper_id, item.revision);
        return {};
      }
      localDoc = localPaper.document;

      try {
        const assetUpload = await ensureDocumentAssetsUploaded(localDoc);
        if (!assetUpload.ok) {
          if (assetUpload.revoked) {
            return { revoked: assetUpload.revoked };
          }
          await storage.markOutboxAttemptFailed(item.paper_id, assetUpload.error, { now: nowMs });
          errors.push(assetUpload.error);
          return {};
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "上传图片资产失败";
        await storage.markOutboxAttemptFailed(item.paper_id, msg, { now: nowMs });
        errors.push(msg);
        return {};
      }

      envelope = createSyncEnvelope({
        paper_id: item.paper_id,
        revision: item.revision,
        version_digest: item.version_digest,
        updated_at: item.updated_at,
        device_id: item.device_id,
        op: "upsert",
        base_revision: item.base_revision,
        base_digest: item.base_digest,
        document: localDoc,
      });
    } else {
      envelope = createSyncEnvelope({
        paper_id: item.paper_id,
        revision: item.revision,
        version_digest: item.version_digest,
        updated_at: item.updated_at,
        device_id: item.device_id,
        op: "delete",
        base_revision: item.base_revision,
        base_digest: item.base_digest,
      });
    }

    let pushRes: Response;
    try {
      pushRes = await fetchWithTimeout(`${serverUrl}/v1/sync/push`, {
        method: "POST",
        headers: {
          ...authHeaders,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(envelope),
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "推送同步失败";
      await storage.markOutboxAttemptFailed(item.paper_id, msg, { now: nowMs });
      errors.push(msg);
      return {};
    }

    const pushBody = await parseJsonSafe(pushRes);

    if (pushRes.status === 401) {
      return {
        revoked: typeof pushBody.code === "string" ? pushBody.code : "UNAUTHORIZED",
      };
    }

    if (pushRes.ok) {
      await storage.ackOutboxItem(item.paper_id, item.revision);
      counts.pushedCount += 1;
      return {};
    }

    if (pushRes.status === 409 && allowConflictResolution) {
      const result = await keepBoth(run, transfers, item, localDoc, pushBody);
      if (result) return result;
    }

    const errMsg =
      typeof pushBody.error === "string"
        ? pushBody.error
        : `推送失败 (${pushRes.status})`;
    await storage.markOutboxAttemptFailed(item.paper_id, errMsg, { now: nowMs });
    errors.push(errMsg);
    return {};
  };

  // 1. Push phase
  const initialOutbox = await storage.listOutbox();
  const toPush = force
    ? initialOutbox.slice().sort((a, b) => {
        const cmp = a.updated_at.localeCompare(b.updated_at);
        return cmp !== 0 ? cmp : a.paper_id.localeCompare(b.paper_id);
      })
    : listReadyOutboxItems(createOfflineOutbox(initialOutbox), nowMs);

  const newlyCreatedCopyIds: string[] = [];
  for (const item of toPush) {
    const outcome = await pushSingleOutboxItem(item, true);
    if (outcome.revoked) {
      await flushUploadedAssets();
      return await makeRevokedResult(outcome.revoked);
    }
    if (outcome.createdCopyIds?.length) {
      newlyCreatedCopyIds.push(...outcome.createdCopyIds);
    }
  }

  // Push newly created conflict copies immediately so both devices see keep-both result.
  if (newlyCreatedCopyIds.length > 0) {
    const refreshedOutbox = await storage.listOutbox();
    for (const copyId of newlyCreatedCopyIds) {
      const copyItem = refreshedOutbox.find((it) => it.paper_id === copyId);
      if (!copyItem) continue;
      const outcome = await pushSingleOutboxItem(copyItem, false);
      if (outcome.revoked) {
        await flushUploadedAssets();
        return await makeRevokedResult(outcome.revoked);
      }
    }
  }

}
