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
} from "../localStore.ts";
import type { LocalSyncConfig } from "../localStore.ts";
import { SyncClientError } from "./types.ts";
import type { CreateSyncClientOptions, SyncStorageAdapter } from "./types.ts";

export const DEFAULT_TIMEOUT_MS = 15_000;
export const DEFAULT_HEALTH_TIMEOUT_MS = 8_000;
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

export function formatRevokedMessage(code?: string): string {
  if (code === "DEVICE_REVOKED") {
    return "本设备授权已被吊销（401），已暂停自动同步。如需恢复，请断开后重新配对。";
  }
  return "同步鉴权失败（401），令牌无效或已被吊销，已暂停自动同步。";
}

export async function parseJsonSafe(res: Response): Promise<Record<string, unknown>> {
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

export function createTransport(options: CreateSyncClientOptions) {
  const storage = options.storage ?? createBrowserSyncStorage();
  const fetchFn = options.fetchImpl ?? globalThis.fetch;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const healthTimeoutMs = options.healthTimeoutMs ?? DEFAULT_HEALTH_TIMEOUT_MS;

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

  return { storage, fetchWithTimeout, healthTimeoutMs, markConfigRevoked, requireActiveConfig };
}

export type Transport = ReturnType<typeof createTransport>;
