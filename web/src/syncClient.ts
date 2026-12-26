/**
 * Local-first multi-device sync client for TutorOS Paper.
 * Speaks the sync-worker HTTP protocol (/v1/*) and keeps unconfigured devices
 * strictly offline (zero network requests).
 */

export type { LocalSyncConfig } from "./localStore.ts";

export * from "./sync/types.ts";
export { normalizeServerUrl, isSyncConfigured, createBrowserSyncStorage } from "./sync/transport.ts";

import type { CreateSyncClientOptions, SyncClient, SyncRunResult } from "./sync/types.ts";
import { createTransport, isSyncConfigured } from "./sync/transport.ts";
import { deviceActions } from "./sync/devices.ts";
import { runSync } from "./sync/run.ts";

export function createSyncClient(options: CreateSyncClientOptions = {}): SyncClient {
  const transport = createTransport(options);
  const { storage } = transport;
  let activeSyncPromise: Promise<SyncRunResult> | null = null;

  return {
    getConfig: () => storage.getSyncConfig(),
    isConfigured: async () => isSyncConfigured(await storage.getSyncConfig()),
    getDeviceId: async () => {
      const cfg = await storage.getSyncConfig();
      if (cfg?.deviceId) return cfg.deviceId;
      return await storage.getOrCreateDeviceId();
    },
    getPendingOutboxCount: async () => (await storage.listOutbox()).length,
    ...deviceActions(transport),
    disconnect: () => storage.clearSyncConfig(),
    syncNow: (opts) => {
      if (activeSyncPromise) {
        return activeSyncPromise;
      }
      const next = runSync(transport, opts).finally(() => {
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
