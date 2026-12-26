import { verifyAssetId, MAX_IMAGE_BYTES } from "../../packages/paper-core/src/assetIntegrity.ts";
/**
 * Local-first multi-device sync client for TutorOS Paper.
 * Speaks the sync-worker HTTP protocol (/v1/*) and keeps unconfigured devices
 * strictly offline (zero network requests).
 */

import { collectReferencedAssetIds } from "../../packages/paper-core/src/bundle.ts";
import {
  createOfflineOutbox,
  createSyncEnvelope,
  listReadyOutboxItems,
  resolveConflictKeepBoth,
  type MarkOutboxFailedOptions,
  type OutboxItem,
  type SyncEnvelope,
} from "../../packages/paper-core/src/sync.ts";
import type { PaperDocument } from "../../packages/paper-core/src/types.ts";
import {
  ackLocalOutboxItem,
  applyRemotePaperDelete,
  applyRemotePaperUpsert,
  clearLocalSyncConfig,
  getLocalAsset,
  getLocalPaper,
  getLocalSyncConfig,
  getOrCreateLocalDeviceId,
  getUploadedAssetIds,
  listLocalOutbox,
  markLocalOutboxAttemptFailed,
  saveLocalAsset,
  saveLocalPaper,
  saveLocalSyncConfig,
  saveUploadedAssetIds,
  type LocalAssetRecord,
  type LocalPaperRecord,
  type LocalSyncConfig,
} from "./localStore.ts";

export type { LocalSyncConfig } from "./localStore.ts";

export interface SyncStorageAdapter {
  getOrCreateDeviceId(): Promise<string>;
  getSyncConfig(): Promise<LocalSyncConfig | null>;
  saveSyncConfig(config: LocalSyncConfig): Promise<void>;
  clearSyncConfig(): Promise<void>;
  getUploadedAssetIds(serverUrl: string): Promise<Set<string>>;
  saveUploadedAssetIds(serverUrl: string, ids: Set<string>): Promise<void>;
  listOutbox(): Promise<OutboxItem[]>;
  ackOutboxItem(paperId: string, ackedRevision: number): Promise<boolean>;
  markOutboxAttemptFailed(
    paperId: string,
    errorMessage: string,
    options?: MarkOutboxFailedOptions
  ): Promise<OutboxItem | null>;
  getPaper(id: string): Promise<LocalPaperRecord | null>;
  saveLocalPaper(doc: PaperDocument, expectedRevision?: number): Promise<LocalPaperRecord>;
  applyRemoteUpsert(doc: PaperDocument): Promise<LocalPaperRecord>;
  applyRemoteDelete(id: string): Promise<void>;
  getAsset(assetId: string): Promise<LocalAssetRecord | null>;
  saveAsset(assetId: string, bytes: Uint8Array, ext?: string): Promise<LocalAssetRecord>;
}

export interface SyncHealthResult {
  ok: boolean;
  service: string;
  timestamp: string;
}

export interface SyncDeviceInfo {
  device_id: string;
  name: string | null;
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

export interface PairingCodeResult {
  pairing_code: string;
  device_id: string;
  issued_at: string;
  expires_at: string;
  bootstrapped: boolean;
  device_token?: string;
  endpoint_hint?: string;
}

export interface ClaimPairingResult {
  device_id: string;
  device_token: string;
  name: string | null;
  created_at: string;
  paired_from_device_id: string;
  endpoint_hint?: string;
}

export interface SyncConflictCopyInfo {
  originalPaperId: string;
  conflictCopyId: string;
  conflictCopyTitle: string;
  reason: string;
}

export type SyncRunStatus =
  | "unconfigured"
  | "ok"
  | "conflict_kept_both"
  | "revoked"
  | "error";

export interface SyncRunResult {
  status: SyncRunStatus;
  pushedCount: number;
  pulledUpserts: number;
  pulledDeletes: number;
  uploadedAssets: number;
  downloadedAssets: number;
  missingAssetIds: string[];
  conflictCopies: SyncConflictCopyInfo[];
  pendingOutboxCount: number;
  cursor: string;
  lastSyncAt: string | null;
  message: string;
  error?: string;
}

export class SyncClientError extends Error {
  status?: number;
  code?: string;

  constructor(message: string, status?: number, code?: string) {
    super(message);
    this.name = "SyncClientError";
    this.status = status;
    this.code = code;
  }
}

export interface CreateSyncClientOptions {
  storage?: SyncStorageAdapter;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  healthTimeoutMs?: number;
}

const SHA256_HEX_PATTERN = /^[0-9a-f]{64}$/;
const DEFAULT_TIMEOUT_MS = 15_000;
const DEFAULT_HEALTH_TIMEOUT_MS = 8_000;
const MAX_PULL_PAGES = 50;
const PULL_PAGE_LIMIT = 100;

export function normalizeServerUrl(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) {
    throw new SyncClientError("请输入同步服务器地址");
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new SyncClientError("同步服务器地址格式无效（需以 http:// 或 https:// 开头）");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new SyncClientError("同步服务器地址仅支持 http:// 或 https:// 协议");
  }
  return parsed.toString().replace(/\/+$/, "");
}

export function isSyncConfigured(config: LocalSyncConfig | null | undefined): config is LocalSyncConfig {
  return Boolean(
    config &&
      typeof config.serverUrl === "string" &&
      config.serverUrl.trim().length > 0 &&
      typeof config.deviceToken === "string" &&
      config.deviceToken.trim().length > 0
  );
}

function isSha256Hex(value: string): boolean {
  return SHA256_HEX_PATTERN.test(value);
}

function mimeForAssetExt(ext: string): string {
  const clean = ext.toLowerCase().replace(/^\./, "");
  if (clean === "jpg" || clean === "jpeg") return "image/jpeg";
  if (clean === "webp") return "image/webp";
  if (clean === "gif") return "image/gif";
  if (clean === "svg") return "image/svg+xml";
  return "image/png";
}

function inferAssetExt(contentType: string | null): string {
  const ct = (contentType ?? "").toLowerCase();
  if (ct.includes("jpeg") || ct.includes("jpg")) return "jpg";
  if (ct.includes("webp")) return "webp";
  if (ct.includes("gif")) return "gif";
  if (ct.includes("svg")) return "svg";
  return "png";
}

function formatRevokedMessage(code?: string): string {
  if (code === "DEVICE_REVOKED") {
    return "本设备授权已被吊销（401），已暂停自动同步。如需恢复，请断开后重新配对。";
  }
  return "同步鉴权失败（401），令牌无效或已被吊销，已暂停自动同步。";
}

async function parseJsonSafe(res: Response): Promise<Record<string, unknown>> {
  try {
    const parsed = await res.json();
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : {};
  } catch {
    return {};
  }
}

export function createBrowserSyncStorage(): SyncStorageAdapter {
  return {
    getOrCreateDeviceId: getOrCreateLocalDeviceId,
    getSyncConfig: getLocalSyncConfig,
    saveSyncConfig: saveLocalSyncConfig,
    clearSyncConfig: clearLocalSyncConfig,
    getUploadedAssetIds,
    saveUploadedAssetIds,
    listOutbox: listLocalOutbox,
    ackOutboxItem: ackLocalOutboxItem,
    markOutboxAttemptFailed: markLocalOutboxAttemptFailed,
    getPaper: getLocalPaper,
    saveLocalPaper,
    applyRemoteUpsert: applyRemotePaperUpsert,
    applyRemoteDelete: applyRemotePaperDelete,
    getAsset: getLocalAsset,
    saveAsset: saveLocalAsset,
  };
}

export interface SyncClient {
  getConfig(): Promise<LocalSyncConfig | null>;
  isConfigured(): Promise<boolean>;
  getDeviceId(): Promise<string>;
  getPendingOutboxCount(): Promise<number>;
  checkHealth(serverUrl?: string): Promise<SyncHealthResult>;
  createPairingCode(options?: {
    serverUrl?: string;
    deviceName?: string;
    ttlMs?: number;
    endpointHint?: string;
  }): Promise<PairingCodeResult>;
  claimPairingCode(
    serverUrl: string,
    pairingCode: string,
    options?: { deviceName?: string }
  ): Promise<ClaimPairingResult>;
  listDevices(): Promise<SyncDeviceInfo[]>;
  revokeDevice(targetDeviceId: string): Promise<{ device_id: string; revoked_at: string; revoked: boolean }>;
  setAutoSyncEnabled(enabled: boolean): Promise<LocalSyncConfig | null>;
  disconnect(): Promise<void>;
  syncNow(options?: { force?: boolean; now?: number | Date }): Promise<SyncRunResult>;
}

export function createSyncClient(options: CreateSyncClientOptions = {}): SyncClient {
  const storage = options.storage ?? createBrowserSyncStorage();
  const fetchFn = options.fetchImpl ?? globalThis.fetch;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const healthTimeoutMs = options.healthTimeoutMs ?? DEFAULT_HEALTH_TIMEOUT_MS;

  let activeSyncPromise: Promise<SyncRunResult> | null = null;

  async function fetchWithTimeout(
    url: string,
    init: RequestInit,
    limitMs = timeoutMs
  ): Promise<Response> {
    if (typeof fetchFn !== "function") {
      throw new SyncClientError("当前环境不支持网络请求");
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), limitMs);
    try {
      return await fetchFn(url, {
        ...init,
        signal: controller.signal,
        cache: "no-store",
      });
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        throw new SyncClientError("同步请求超时，请检查网络或服务器地址");
      }
      throw new SyncClientError(
        err instanceof Error ? `网络错误：${err.message}` : "无法连接同步服务器"
      );
    } finally {
      clearTimeout(timer);
    }
  }

  async function markConfigRevoked(config: LocalSyncConfig, message: string): Promise<void> {
    await storage.saveSyncConfig({
      ...config,
      revoked: true,
      autoSyncEnabled: false,
      lastError: message,
    });
  }

  async function requireActiveConfig(): Promise<LocalSyncConfig> {
    const config = await storage.getSyncConfig();
    if (!isSyncConfigured(config)) {
      throw new SyncClientError("尚未配置多端同步服务器", undefined, "UNCONFIGURED");
    }
    return config;
  }

  async function checkHealth(rawServerUrl?: string): Promise<SyncHealthResult> {
    let targetUrl: string;
    if (rawServerUrl !== undefined && rawServerUrl.trim().length > 0) {
      targetUrl = normalizeServerUrl(rawServerUrl);
    } else {
      const cfg = await requireActiveConfig();
      targetUrl = normalizeServerUrl(cfg.serverUrl);
    }
    const res = await fetchWithTimeout(
      `${targetUrl}/v1/health`,
      { method: "GET" },
      healthTimeoutMs
    );
    const body = await parseJsonSafe(res);
    if (!res.ok || body.ok !== true) {
      const errMsg = typeof body.error === "string" ? body.error : `健康检查失败 (${res.status})`;
      throw new SyncClientError(errMsg, res.status, typeof body.code === "string" ? body.code : undefined);
    }
    return {
      ok: true,
      service: typeof body.service === "string" ? body.service : "tutoros-paper-sync",
      timestamp: typeof body.timestamp === "string" ? body.timestamp : new Date().toISOString(),
    };
  }

  async function createPairingCode(opts?: {
    serverUrl?: string;
    deviceName?: string;
    ttlMs?: number;
    endpointHint?: string;
  }): Promise<PairingCodeResult> {
    const existingConfig = await storage.getSyncConfig();
    const targetUrl =
      opts?.serverUrl && opts.serverUrl.trim().length > 0
        ? normalizeServerUrl(opts.serverUrl)
        : existingConfig?.serverUrl
          ? normalizeServerUrl(existingConfig.serverUrl)
          : (() => {
              throw new SyncClientError("请先填写同步服务器地址");
            })();

    const canReuseToken =
      isSyncConfigured(existingConfig) &&
      !existingConfig.revoked &&
      normalizeServerUrl(existingConfig.serverUrl) === targetUrl;

    const deviceId = canReuseToken
      ? existingConfig.deviceId || (await storage.getOrCreateDeviceId())
      : await storage.getOrCreateDeviceId();

    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (canReuseToken) {
      headers.Authorization = `Bearer ${existingConfig.deviceToken}`;
    }

    const payload: Record<string, unknown> = {
      device_id: deviceId,
      device_name: opts?.deviceName?.trim() || existingConfig?.deviceName || "TutorOS Paper 设备",
    };
    if (opts?.ttlMs !== undefined) {
      payload.ttl_ms = opts.ttlMs;
    }
    if (opts?.endpointHint?.trim()) {
      payload.endpoint_hint = opts.endpointHint.trim();
    }

    const res = await fetchWithTimeout(`${targetUrl}/v1/pair/create`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    const body = await parseJsonSafe(res);

    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      if (canReuseToken) {
        const msg = formatRevokedMessage(code);
        await markConfigRevoked(existingConfig, msg);
        throw new SyncClientError(msg, 401, code);
      }
      throw new SyncClientError(
        "该同步服务器已绑定过设备。请在已绑定设备上生成配对码，再用「输入配对码绑定」接入本机。",
        401,
        code
      );
    }

    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `生成配对码失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    const result: PairingCodeResult = {
      pairing_code: String(body.pairing_code ?? ""),
      device_id: String(body.device_id ?? deviceId),
      issued_at: String(body.issued_at ?? ""),
      expires_at: String(body.expires_at ?? ""),
      bootstrapped: Boolean(body.bootstrapped),
      ...(typeof body.device_token === "string" ? { device_token: body.device_token } : {}),
      ...(typeof body.endpoint_hint === "string" ? { endpoint_hint: body.endpoint_hint } : {}),
    };

    if (result.bootstrapped && result.device_token) {
      await storage.saveSyncConfig({
        serverUrl: targetUrl,
        deviceToken: result.device_token,
        deviceId: result.device_id,
        deviceName: opts?.deviceName?.trim() || "本机设备",
        cursor: "0",
        lastSyncAt: null,
        autoSyncEnabled: true,
        revoked: false,
        lastError: null,
      });
    }

    return result;
  }

  async function claimPairingCode(
    rawServerUrl: string,
    rawPairingCode: string,
    opts?: { deviceName?: string }
  ): Promise<ClaimPairingResult> {
    const targetUrl = normalizeServerUrl(rawServerUrl);
    const code = rawPairingCode.trim().toUpperCase();
    if (!code) {
      throw new SyncClientError("请输入配对码");
    }
    const deviceId = await storage.getOrCreateDeviceId();
    const deviceName = opts?.deviceName?.trim() || "TutorOS Paper 设备";

    const res = await fetchWithTimeout(`${targetUrl}/v1/pair/claim`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pairing_code: code,
        device_id: deviceId,
        device_name: deviceName,
      }),
    });
    const body = await parseJsonSafe(res);
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `配对失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    const result: ClaimPairingResult = {
      device_id: String(body.device_id ?? deviceId),
      device_token: String(body.device_token ?? ""),
      name: typeof body.name === "string" ? body.name : deviceName,
      created_at: String(body.created_at ?? new Date().toISOString()),
      paired_from_device_id: String(body.paired_from_device_id ?? ""),
      ...(typeof body.endpoint_hint === "string" ? { endpoint_hint: body.endpoint_hint } : {}),
    };

    if (!result.device_token) {
      throw new SyncClientError("服务器未返回设备令牌", res.status);
    }

    await storage.saveSyncConfig({
      serverUrl: targetUrl,
      deviceToken: result.device_token,
      deviceId: result.device_id,
      deviceName: result.name ?? deviceName,
      cursor: "0",
      lastSyncAt: null,
      autoSyncEnabled: true,
      revoked: false,
      lastError: null,
    });

    return result;
  }

  async function listDevices(): Promise<SyncDeviceInfo[]> {
    const config = await requireActiveConfig();
    const serverUrl = normalizeServerUrl(config.serverUrl);
    const res = await fetchWithTimeout(`${serverUrl}/v1/devices`, {
      method: "GET",
      headers: { Authorization: `Bearer ${config.deviceToken}` },
    });
    const body = await parseJsonSafe(res);
    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      const msg = formatRevokedMessage(code);
      await markConfigRevoked(config, msg);
      throw new SyncClientError(msg, 401, code);
    }
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `获取设备列表失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }
    return Array.isArray(body.devices) ? (body.devices as SyncDeviceInfo[]) : [];
  }

  async function revokeDevice(
    targetDeviceId: string
  ): Promise<{ device_id: string; revoked_at: string; revoked: boolean }> {
    const config = await requireActiveConfig();
    const serverUrl = normalizeServerUrl(config.serverUrl);
    const res = await fetchWithTimeout(
      `${serverUrl}/v1/devices/${encodeURIComponent(targetDeviceId)}/revoke`,
      {
        method: "POST",
        headers: { Authorization: `Bearer ${config.deviceToken}` },
      }
    );
    const body = await parseJsonSafe(res);
    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      const msg = formatRevokedMessage(code);
      await markConfigRevoked(config, msg);
      throw new SyncClientError(msg, 401, code);
    }
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `吊销设备失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    if (targetDeviceId === config.deviceId) {
      await markConfigRevoked(config, "本设备已被吊销，已暂停自动同步。");
    }

    return {
      device_id: String(body.device_id ?? targetDeviceId),
      revoked_at: String(body.revoked_at ?? new Date().toISOString()),
      revoked: Boolean(body.revoked ?? true),
    };
  }

  async function setAutoSyncEnabled(enabled: boolean): Promise<LocalSyncConfig | null> {
    const config = await storage.getSyncConfig();
    if (!config) return null;
    const next: LocalSyncConfig = {
      ...config,
      autoSyncEnabled: enabled && !config.revoked,
    };
    await storage.saveSyncConfig(next);
    return next;
  }

  async function runSyncInternal(opts?: { force?: boolean; now?: number | Date }): Promise<SyncRunResult> {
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

    const serverUrl = normalizeServerUrl(config.serverUrl);
    const authHeaders = {
      Authorization: `Bearer ${config.deviceToken}`,
    };

    const uploadedAssetSet = await storage.getUploadedAssetIds(serverUrl);
    let uploadedDirty = false;

    let pushedCount = 0;
    let pulledUpserts = 0;
    let pulledDeletes = 0;
    let uploadedAssets = 0;
    let downloadedAssets = 0;
    const missingAssetSet = new Set<string>();
    const conflictCopies: SyncConflictCopyInfo[] = [];
    const errors: string[] = [];

    const makeRevokedResult = async (code?: string): Promise<SyncRunResult> => {
      const msg = formatRevokedMessage(code);
      await markConfigRevoked(config, msg);
      const pending = await storage.listOutbox();
      return {
        status: "revoked",
        pushedCount,
        pulledUpserts,
        pulledDeletes,
        uploadedAssets,
        downloadedAssets,
        missingAssetIds: Array.from(missingAssetSet),
        conflictCopies,
        pendingOutboxCount: pending.length,
        cursor: config.cursor || "0",
        lastSyncAt: config.lastSyncAt,
        message: msg,
        error: msg,
      };
    };

    const flushUploadedAssets = async () => {
      if (uploadedDirty) {
        await storage.saveUploadedAssetIds(serverUrl, uploadedAssetSet);
        uploadedDirty = false;
      }
    };

    const ensureDocumentAssetsUploaded = async (
      doc: PaperDocument
    ): Promise<{ ok: true } | { ok: false; revoked?: string; error: string }> => {
      const ids = collectReferencedAssetIds(doc);
      for (const assetId of ids) {
        if (!isSha256Hex(assetId) || uploadedAssetSet.has(assetId)) {
          continue;
        }
        const localAsset = await storage.getAsset(assetId);
        if (!localAsset) {
          missingAssetSet.add(assetId);
          continue;
        }
        const bytesCopy = new Uint8Array(localAsset.bytes.byteLength);
        bytesCopy.set(localAsset.bytes);
        const putRes = await fetchWithTimeout(`${serverUrl}/v1/assets/${assetId}`, {
          method: "PUT",
          headers: {
            ...authHeaders,
            "Content-Type": mimeForAssetExt(localAsset.ext),
          },
          body: bytesCopy,
        });
        if (putRes.status === 401) {
          const body = await parseJsonSafe(putRes);
          return {
            ok: false,
            revoked: typeof body.code === "string" ? body.code : "UNAUTHORIZED",
            error: formatRevokedMessage(typeof body.code === "string" ? body.code : undefined),
          };
        }
        if (!putRes.ok) {
          const body = await parseJsonSafe(putRes);
          return {
            ok: false,
            error:
              typeof body.error === "string"
                ? `上传图片资产失败：${body.error}`
                : `上传图片资产失败 (${putRes.status})`,
          };
        }
        uploadedAssetSet.add(assetId);
        uploadedDirty = true;
        uploadedAssets += 1;
      }
      await flushUploadedAssets();
      return { ok: true };
    };

    const ensureDocumentAssetsDownloaded = async (
      doc: PaperDocument
    ): Promise<{ ok: true } | { ok: false; revoked?: string }> => {
      const ids = collectReferencedAssetIds(doc);
      for (const assetId of ids) {
        if (!isSha256Hex(assetId)) {
          continue;
        }
        const existing = await storage.getAsset(assetId);
        if (existing) {
          continue;
        }
        try {
          const getRes = await fetchWithTimeout(`${serverUrl}/v1/assets/${assetId}`, {
            method: "GET",
            headers: authHeaders,
          });
          if (getRes.status === 401) {
            const body = await parseJsonSafe(getRes);
            return {
              ok: false,
              revoked: typeof body.code === "string" ? body.code : "UNAUTHORIZED",
            };
          }
          if (!getRes.ok) {
            missingAssetSet.add(assetId);
            continue;
          }
          if (Number(getRes.headers.get("content-length")) > MAX_IMAGE_BYTES) throw new Error("同步图片过大");
          if (!getRes.body) throw new Error("同步图片为空");
          const reader = getRes.body.getReader();
          let length = 0;
          const chunks: Uint8Array[] = [];
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            length += value.length;
            if (length > MAX_IMAGE_BYTES) {
              await reader.cancel();
              throw new Error("同步图片过大");
            }
            chunks.push(value);
          }
          const bytes = new Uint8Array(length);
          let offset = 0;
          for (const chunk of chunks) {
            bytes.set(chunk, offset);
            offset += chunk.length;
          }
          await verifyAssetId(assetId, bytes);
          const ext = inferAssetExt(getRes.headers.get("content-type"));
          await storage.saveAsset(assetId, bytes, ext);
          uploadedAssetSet.add(assetId);
          uploadedDirty = true;
          downloadedAssets += 1;
        } catch {
          missingAssetSet.add(assetId);
        }
      }
      await flushUploadedAssets();
      return { ok: true };
    };

    const pushSingleOutboxItem = async (
      item: OutboxItem,
      allowConflictResolution: boolean
    ): Promise<{ revoked?: string; createdCopyIds?: string[] }> => {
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
        pushedCount += 1;
        return {};
      }

      if (pushRes.status === 409 && allowConflictResolution) {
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
          pulledUpserts += 1;
          return {};
        }

        if (currentEnv && currentEnv.op === "delete") {
          await storage.applyRemoteDelete(item.paper_id);
          await storage.ackOutboxItem(item.paper_id, item.revision);
          pulledDeletes += 1;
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
    const toPush = opts?.force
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
            pulledDeletes += 1;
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
            pulledUpserts += 1;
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

  return {
    getConfig: () => storage.getSyncConfig(),
    isConfigured: async () => isSyncConfigured(await storage.getSyncConfig()),
    getDeviceId: async () => {
      const cfg = await storage.getSyncConfig();
      if (cfg?.deviceId) return cfg.deviceId;
      return await storage.getOrCreateDeviceId();
    },
    getPendingOutboxCount: async () => (await storage.listOutbox()).length,
    checkHealth,
    createPairingCode,
    claimPairingCode,
    listDevices,
    revokeDevice,
    setAutoSyncEnabled,
    disconnect: () => storage.clearSyncConfig(),
    syncNow: (opts) => {
      if (activeSyncPromise) {
        return activeSyncPromise;
      }
      const next = runSyncInternal(opts).finally(() => {
        activeSyncPromise = null;
      });
      activeSyncPromise = next;
      return next;
    },
  };
}

let defaultClientInstance: SyncClient | null = null;

export function getDefaultSyncClient(): SyncClient {
  if (!defaultClientInstance) {
    defaultClientInstance = createSyncClient();
  }
  return defaultClientInstance;
}
