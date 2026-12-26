import type { LocalSyncConfig } from "../localStore.ts";
import { assetTransfers } from "./assets.ts";
import { pullChanges } from "./pull.ts";
import { pushChanges } from "./push.ts";
import { formatRevokedMessage, isSyncConfigured, normalizeServerUrl } from "./transport.ts";
import type { Transport } from "./transport.ts";
import type { SyncConflictCopyInfo, SyncRunResult, SyncRunStatus } from "./types.ts";

export function createRun(transport: Transport, config: LocalSyncConfig, nowMs: number, nowIso: string) {
  const { storage, markConfigRevoked } = transport;
  const serverUrl = normalizeServerUrl(config.serverUrl);
  const authHeaders = {
    Authorization: `Bearer ${config.deviceToken}`,
  };

  const counts = {
    pushedCount: 0, pulledUpserts: 0, pulledDeletes: 0, uploadedAssets: 0, downloadedAssets: 0,
  };
  const missingAssetSet = new Set<string>();
  const conflictCopies: SyncConflictCopyInfo[] = [];
  const errors: string[] = [];

  const makeRevokedResult = async (code?: string): Promise<SyncRunResult> => {
    const msg = formatRevokedMessage(code);
    await markConfigRevoked(config, msg);
    const pending = await storage.listOutbox();
    return {
      status: "revoked",
      ...counts,
      missingAssetIds: Array.from(missingAssetSet),
      conflictCopies,
      pendingOutboxCount: pending.length,
      cursor: config.cursor || "0",
      lastSyncAt: config.lastSyncAt,
      message: msg,
      error: msg,
    };
  };

  return {
    ...transport, config, nowMs, nowIso, serverUrl, authHeaders, counts,
    missingAssetSet, conflictCopies, errors, makeRevokedResult,
  };
}

export type SyncRun = ReturnType<typeof createRun>;

export async function runSync(transport: Transport, opts?: { force?: boolean; now?: number | Date }): Promise<SyncRunResult> {
  const { storage } = transport;
  const nowDate = opts?.now instanceof Date
    ? opts.now
    : typeof opts?.now === "number"
      ? new Date(opts.now)
      : new Date();
  const nowMs = nowDate.getTime();
  const nowIso = nowDate.toISOString();

  const config = await storage.getSyncConfig();
  if (!isSyncConfigured(config)) {
    const pending = await storage.listOutbox();
    return {
      status: "unconfigured",
      pushedCount: 0,
      pulledUpserts: 0,
      pulledDeletes: 0,
      uploadedAssets: 0,
      downloadedAssets: 0,
      missingAssetIds: [],
      conflictCopies: [],
      pendingOutboxCount: pending.length,
      cursor: "0",
      lastSyncAt: null,
      message: "纯单机模式（未配置多端同步）",
    };
  }

  if (config.revoked && !opts?.force) {
    const pending = await storage.listOutbox();
    return {
      status: "revoked",
      pushedCount: 0,
      pulledUpserts: 0,
      pulledDeletes: 0,
      uploadedAssets: 0,
      downloadedAssets: 0,
      missingAssetIds: [],
      conflictCopies: [],
      pendingOutboxCount: pending.length,
      cursor: config.cursor || "0",
      lastSyncAt: config.lastSyncAt,
      message: config.lastError || formatRevokedMessage("DEVICE_REVOKED"),
      error: config.lastError || formatRevokedMessage("DEVICE_REVOKED"),
    };
  }

  const run = createRun(transport, config, nowMs, nowIso);
  const transfers = await assetTransfers(run);
  const stopped = await pushChanges(run, transfers, opts?.force);
  if (stopped) return stopped;
  const cursor = await pullChanges(run, transfers);
  if (typeof cursor !== "string") return cursor;
  const { errors, conflictCopies, missingAssetSet } = run;
  const { pushedCount, pulledUpserts, pulledDeletes, uploadedAssets, downloadedAssets } = run.counts;
  const finalOutbox = await storage.listOutbox();
  const hasErrors = errors.length > 0;
  const lastSyncAt = hasErrors ? config.lastSyncAt : nowIso;
  const lastError = hasErrors ? errors[0] : null;

  await storage.saveSyncConfig({
    ...config,
    cursor,
    lastSyncAt,
    revoked: false,
    lastError,
  });

  let status: SyncRunStatus = "ok";
  let message = "同步完成";
  if (conflictCopies.length > 0) {
    status = "conflict_kept_both";
    const titles = conflictCopies.map((c) => `「${c.conflictCopyTitle}」`).join("、");
    message = `检测到并发冲突，已保留远端版本并生成本地冲突副本：${titles}`;
  } else if (hasErrors) {
    status = "error";
    message = `同步部分失败：${errors[0]}`;
  } else {
    const parts: string[] = [];
    if (pushedCount > 0) parts.push(`推送 ${pushedCount} 项`);
    if (pulledUpserts > 0) parts.push(`拉取 ${pulledUpserts} 份更新`);
    if (pulledDeletes > 0) parts.push(`同步 ${pulledDeletes} 项删除`);
    if (uploadedAssets > 0) parts.push(`上传 ${uploadedAssets} 张图片`);
    if (downloadedAssets > 0) parts.push(`下载 ${downloadedAssets} 张图片`);
    message = parts.length > 0 ? `同步完成：${parts.join("，")}` : "已是最新，无需同步";
  }

  return {
    status,
    pushedCount,
    pulledUpserts,
    pulledDeletes,
    uploadedAssets,
    downloadedAssets,
    missingAssetIds: Array.from(missingAssetSet),
    conflictCopies,
    pendingOutboxCount: finalOutbox.length,
    cursor,
    lastSyncAt,
    message,
    ...(hasErrors ? { error: errors.join("；") } : {}),
  };
}
