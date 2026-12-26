import type { MarkOutboxFailedOptions, OutboxItem } from "../../../packages/paper-core/src/sync.ts";
import type { PaperDocument } from "../../../packages/paper-core/src/types.ts";
import type { LocalAssetRecord, LocalPaperRecord, LocalSyncConfig } from "../localStore.ts";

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
