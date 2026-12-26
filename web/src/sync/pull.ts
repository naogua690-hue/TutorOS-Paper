import type { SyncEnvelope } from "../../../packages/paper-core/src/sync.ts";
import type { Transfers } from "./assets.ts";
import type { SyncRun } from "./run.ts";
import { parseJsonSafe } from "./transport.ts";
import type { SyncRunResult } from "./types.ts";

export const MAX_PULL_PAGES = 50;
export const PULL_PAGE_LIMIT = 100;

export async function pullChanges(run: SyncRun, transfers: Transfers): Promise<string | SyncRunResult> {
  const { storage, fetchWithTimeout, serverUrl, authHeaders, counts, errors, config, makeRevokedResult } = run;
  const { ensureDocumentAssetsDownloaded, flushUploadedAssets } = transfers;
  // 2. Pull phase (incremental by cursor)
  let cursor = config.cursor || "0";
  const pendingAfterPush = await storage.listOutbox();
  const pendingPaperIds = new Set(pendingAfterPush.map((it) => it.paper_id));

  for (let page = 0; page < MAX_PULL_PAGES; page += 1) {
    let pullRes: Response;
    try {
      const query = new URLSearchParams({
        cursor,
        limit: String(PULL_PAGE_LIMIT),
      });
      pullRes = await fetchWithTimeout(`${serverUrl}/v1/sync/pull?${query.toString()}`, {
        method: "GET",
        headers: authHeaders,
      });
    } catch (err) {
      errors.push(err instanceof Error ? err.message : "拉取同步失败");
      break;
    }

    const pullBody = await parseJsonSafe(pullRes);
    if (pullRes.status === 401) {
      await flushUploadedAssets();
      return await makeRevokedResult(
        typeof pullBody.code === "string" ? pullBody.code : "UNAUTHORIZED"
      );
    }
    if (!pullRes.ok) {
      errors.push(
        typeof pullBody.error === "string"
          ? pullBody.error
          : `拉取同步失败 (${pullRes.status})`
      );
      break;
    }

    const envelopes = Array.isArray(pullBody.envelopes)
      ? (pullBody.envelopes as SyncEnvelope[])
      : [];

    for (const env of envelopes) {
      if (!env || typeof env.paper_id !== "string") continue;
      if (pendingPaperIds.has(env.paper_id)) {
        // Do not overwrite papers with pending local outbox edits.
        continue;
      }
      if (env.op === "delete") {
        const existing = await storage.getPaper(env.paper_id);
        await storage.applyRemoteDelete(env.paper_id);
        if (existing) {
          counts.pulledDeletes += 1;
        }
        continue;
      }
      if (env.op === "upsert" && env.document) {
        const existing = await storage.getPaper(env.paper_id);
        const alreadySame =
          existing !== null &&
          existing.revision === env.revision &&
          existing.document.meta.version_digest === env.version_digest;

        const dl = await ensureDocumentAssetsDownloaded(env.document);
        if (!dl.ok && dl.revoked) {
          await flushUploadedAssets();
          return await makeRevokedResult(dl.revoked);
        }

        await storage.applyRemoteUpsert(env.document);
        if (!alreadySame) {
          counts.pulledUpserts += 1;
        }
      }
    }

    const nextCursorRaw = pullBody.next_cursor ?? pullBody.cursor;
    if (typeof nextCursorRaw === "string" && nextCursorRaw.trim().length > 0) {
      cursor = nextCursorRaw.trim();
    }
    await storage.saveSyncConfig({
      ...config,
      cursor,
      revoked: false,
    });

    if (!pullBody.has_more) {
      break;
    }
  }

  await flushUploadedAssets();

  return cursor;
}
