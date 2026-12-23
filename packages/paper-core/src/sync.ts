/**
 * Local-first sync protocol core for TutorOS Paper.
 * Pure TypeScript: zero DOM, zero Node, zero platform-specific code.
 */

import type { PaperDocument } from "./types.ts";

export const SYNC_ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;
export const PAIRING_CODE_PATTERN = /^[A-Z0-9][A-Z0-9-]{2,30}[A-Z0-9]$/;
export const SYNC_DIGEST_PATTERN = /^[A-Za-z0-9:_-]{4,128}$/;

export const DEFAULT_PAIRING_TTL_MS = 5 * 60 * 1000;
export const DEFAULT_OUTBOX_BASE_BACKOFF_MS = 1000;
export const DEFAULT_OUTBOX_MAX_BACKOFF_MS = 5 * 60 * 1000;

export type SyncOp = "upsert" | "delete";

export type ValidationResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: string };

export interface PairingPayload {
  pairing_code: string;
  device_id: string;
  endpoint_hint?: string;
  issued_at: string;
  expires_at: string;
}

export interface GeneratePairingPayloadInput {
  device_id: string;
  endpoint_hint?: string;
  ttl_ms?: number;
  now?: number | string | Date;
  pairing_code?: string;
}

export interface SyncEnvelope {
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: SyncOp;
  base_revision?: number;
  base_digest?: string;
  document?: PaperDocument;
}

export interface SyncDelta {
  device_id: string;
  created_at: string;
  envelopes: SyncEnvelope[];
  cursor?: string;
}

export interface SyncVersionRef {
  revision: number;
  version_digest: string;
  base_revision?: number;
  base_digest?: string;
}

export type SyncConflictStatus =
  | "in_sync"
  | "local_ahead"
  | "remote_ahead"
  | "conflict_same_revision"
  | "conflict_diverged";

export interface SyncConflictResult {
  hasConflict: boolean;
  status: SyncConflictStatus;
  reason: string;
}

export interface KeepBothConflictResolution {
  canonicalRemote: PaperDocument;
  localCopy: PaperDocument;
  localCopyId: string;
}

export interface OutboxItem {
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: SyncOp;
  base_revision?: number;
  base_digest?: string;
  attempt_count: number;
  last_error?: string;
  next_retry_at: string;
}

export interface OfflineOutboxState {
  items: OutboxItem[];
}

export interface EnqueueOutboxInput {
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at?: string;
  device_id: string;
  op: SyncOp;
  base_revision?: number;
  base_digest?: string;
  next_retry_at?: string;
}

export interface MarkOutboxFailedOptions {
  now?: number | string | Date;
  baseBackoffMs?: number;
  maxBackoffMs?: number;
}

let syncIdSeq = 0;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseTimestampMs(input: number | string | Date): number | null {
  if (input instanceof Date) {
    const ms = input.getTime();
    return Number.isFinite(ms) ? ms : null;
  }
  if (typeof input === "number") {
    return Number.isFinite(input) ? input : null;
  }
  if (typeof input === "string" && input.trim().length > 0) {
    const ms = Date.parse(input);
    return Number.isFinite(ms) ? ms : null;
  }
  return null;
}

function isIsoDateString(value: unknown): value is string {
  if (typeof value !== "string" || value.trim().length === 0) return false;
  return Number.isFinite(Date.parse(value));
}

function cloneJson<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function isValidSyncId(value: unknown): value is string {
  return typeof value === "string" && SYNC_ID_PATTERN.test(value);
}

export function generateDeviceId(prefix = "dev"): string {
  const safePrefix = prefix.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 16) || "dev";
  syncIdSeq += 1;
  const timePart = Date.now().toString(36);
  const seqPart = syncIdSeq.toString(36);
  const randPart = Math.floor(Math.random() * 0xffffffff)
    .toString(36)
    .slice(0, 8);
  const raw = `${safePrefix}_${timePart}_${seqPart}_${randPart}`;
  return raw.slice(0, 64);
}

export function generatePairingCode(): string {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let raw = "";
  const g = typeof globalThis !== "undefined" ? (globalThis as { crypto?: { getRandomValues?: (arr: Uint8Array) => Uint8Array } }) : undefined;
  if (g?.crypto?.getRandomValues) {
    const buf = new Uint8Array(8);
    g.crypto.getRandomValues(buf);
    for (let i = 0; i < 8; i += 1) {
      raw += alphabet[buf[i] % alphabet.length];
    }
  } else {
    syncIdSeq += 1;
    let seed = (Date.now() ^ (syncIdSeq * 2654435761)) >>> 0;
    for (let i = 0; i < 8; i += 1) {
      seed = (seed * 1664525 + 1013904223 + Math.floor(Math.random() * 256)) >>> 0;
      raw += alphabet[seed % alphabet.length];
    }
  }
  return `${raw.slice(0, 4)}-${raw.slice(4, 8)}`;
}

/**
 * Lightweight pure-JS deterministic 64-bit hex digest (dual FNV-1a).
 * Zero platform/crypto dependencies.
 */
export function computeSyncDigest(input: string): string {
  let h1 = 0x811c9dc5;
  let h2 = 0x01000193;
  for (let i = 0; i < input.length; i += 1) {
    const ch = input.charCodeAt(i);
    h1 ^= ch;
    h1 = Math.imul(h1, 0x01000193) >>> 0;
    h2 ^= ch ^ ((i & 0xff) + 0x9e);
    h2 = Math.imul(h2, 0x85ebca6b) >>> 0;
  }
  return (h1 >>> 0).toString(16).padStart(8, "0") + (h2 >>> 0).toString(16).padStart(8, "0");
}

/* -------------------------------------------------------------------------- */
/* PairingPayload                                                             */
/* -------------------------------------------------------------------------- */

export function generatePairingPayload(input: GeneratePairingPayloadInput): PairingPayload {
  if (!isValidSyncId(input.device_id)) {
    throw new Error(`Invalid device_id: must match ${SYNC_ID_PATTERN}`);
  }
  const nowMs = parseTimestampMs(input.now ?? Date.now());
  if (nowMs === null) {
    throw new Error("Invalid now timestamp for pairing payload");
  }
  const ttlMs = input.ttl_ms ?? DEFAULT_PAIRING_TTL_MS;
  if (typeof ttlMs !== "number" || !Number.isFinite(ttlMs) || ttlMs <= 0) {
    throw new Error("Invalid ttl_ms: must be a positive finite number");
  }

  const code = (input.pairing_code ?? generatePairingCode()).trim().toUpperCase();
  const payload: PairingPayload = {
    pairing_code: code,
    device_id: input.device_id,
    issued_at: new Date(nowMs).toISOString(),
    expires_at: new Date(nowMs + ttlMs).toISOString(),
  };

  if (input.endpoint_hint !== undefined) {
    payload.endpoint_hint = input.endpoint_hint.trim();
  }

  const checked = validatePairingPayload(payload);
  if (!checked.ok) {
    throw new Error(checked.error);
  }
  return checked.value;
}

export function validatePairingPayload(input: unknown): ValidationResult<PairingPayload> {
  if (!isRecord(input)) {
    return { ok: false, error: "PairingPayload must be an object" };
  }

  const code = typeof input.pairing_code === "string" ? input.pairing_code.trim().toUpperCase() : "";
  if (!PAIRING_CODE_PATTERN.test(code)) {
    return { ok: false, error: "Invalid pairing_code format" };
  }

  if (!isValidSyncId(input.device_id)) {
    return { ok: false, error: "Invalid device_id format" };
  }

  if (!isIsoDateString(input.issued_at)) {
    return { ok: false, error: "Invalid issued_at timestamp" };
  }
  if (!isIsoDateString(input.expires_at)) {
    return { ok: false, error: "Invalid expires_at timestamp" };
  }

  const issuedMs = Date.parse(input.issued_at);
  const expiresMs = Date.parse(input.expires_at);
  if (expiresMs <= issuedMs) {
    return { ok: false, error: "expires_at must be strictly after issued_at" };
  }

  let endpointHint: string | undefined;
  if (input.endpoint_hint !== undefined) {
    if (typeof input.endpoint_hint !== "string") {
      return { ok: false, error: "endpoint_hint must be a string" };
    }
    const trimmed = input.endpoint_hint.trim();
    if (trimmed.length === 0 || /\s/.test(trimmed)) {
      return { ok: false, error: "Invalid endpoint_hint" };
    }
    endpointHint = trimmed;
  }

  const value: PairingPayload = {
    pairing_code: code,
    device_id: input.device_id,
    issued_at: new Date(issuedMs).toISOString(),
    expires_at: new Date(expiresMs).toISOString(),
  };
  if (endpointHint !== undefined) {
    value.endpoint_hint = endpointHint;
  }
  return { ok: true, value };
}

export function isPairingPayloadExpired(
  payload: PairingPayload,
  now: number | string | Date = Date.now()
): boolean {
  const expiresMs = parseTimestampMs(payload.expires_at);
  const nowMs = parseTimestampMs(now);
  if (expiresMs === null || nowMs === null) {
    return true;
  }
  return nowMs >= expiresMs;
}

/* -------------------------------------------------------------------------- */
/* SyncEnvelope & SyncDelta                                                   */
/* -------------------------------------------------------------------------- */

export function validateSyncEnvelope(input: unknown): ValidationResult<SyncEnvelope> {
  if (!isRecord(input)) {
    return { ok: false, error: "SyncEnvelope must be an object" };
  }

  if (!isValidSyncId(input.paper_id)) {
    return { ok: false, error: "Invalid paper_id" };
  }

  if (
    typeof input.revision !== "number" ||
    !Number.isInteger(input.revision) ||
    input.revision < 1
  ) {
    return { ok: false, error: "Invalid revision: must be an integer >= 1" };
  }

  if (
    typeof input.version_digest !== "string" ||
    !SYNC_DIGEST_PATTERN.test(input.version_digest)
  ) {
    return { ok: false, error: "Invalid version_digest" };
  }

  if (!isIsoDateString(input.updated_at)) {
    return { ok: false, error: "Invalid updated_at timestamp" };
  }

  if (!isValidSyncId(input.device_id)) {
    return { ok: false, error: "Invalid device_id" };
  }

  if (input.op !== "upsert" && input.op !== "delete") {
    return { ok: false, error: "Invalid op: must be 'upsert' or 'delete'" };
  }

  if (input.base_revision !== undefined) {
    if (
      typeof input.base_revision !== "number" ||
      !Number.isInteger(input.base_revision) ||
      input.base_revision < 0
    ) {
      return { ok: false, error: "Invalid base_revision: must be an integer >= 0" };
    }
  }

  if (input.base_digest !== undefined) {
    if (
      typeof input.base_digest !== "string" ||
      !SYNC_DIGEST_PATTERN.test(input.base_digest)
    ) {
      return { ok: false, error: "Invalid base_digest" };
    }
  }

  if (input.document !== undefined) {
    const maybeDoc = input.document;
    if (!isRecord(maybeDoc) || maybeDoc.schema_version !== "1.0") {
      return { ok: false, error: "Invalid document payload in SyncEnvelope" };
    }
  }

  const value: SyncEnvelope = {
    paper_id: input.paper_id,
    revision: input.revision,
    version_digest: input.version_digest,
    updated_at: new Date(Date.parse(input.updated_at)).toISOString(),
    device_id: input.device_id,
    op: input.op,
  };
  if (input.base_revision !== undefined) {
    value.base_revision = input.base_revision;
  }
  if (input.base_digest !== undefined) {
    value.base_digest = input.base_digest;
  }
  if (input.document !== undefined) {
    value.document = input.document as unknown as PaperDocument;
  }

  return { ok: true, value };
}

export function createSyncEnvelope(
  input: Omit<SyncEnvelope, "updated_at"> & { updated_at?: string }
): SyncEnvelope {
  const candidate = {
    ...input,
    updated_at: input.updated_at ?? new Date().toISOString(),
  };
  const checked = validateSyncEnvelope(candidate);
  if (!checked.ok) {
    throw new Error(checked.error);
  }
  return checked.value;
}

export function validateSyncDelta(input: unknown): ValidationResult<SyncDelta> {
  if (!isRecord(input)) {
    return { ok: false, error: "SyncDelta must be an object" };
  }

  if (!isValidSyncId(input.device_id)) {
    return { ok: false, error: "Invalid device_id in SyncDelta" };
  }

  if (!isIsoDateString(input.created_at)) {
    return { ok: false, error: "Invalid created_at in SyncDelta" };
  }

  if (!Array.isArray(input.envelopes)) {
    return { ok: false, error: "envelopes must be an array" };
  }

  const envelopes: SyncEnvelope[] = [];
  for (let i = 0; i < input.envelopes.length; i += 1) {
    const res = validateSyncEnvelope(input.envelopes[i]);
    if (!res.ok) {
      return { ok: false, error: `Invalid envelope at index ${i}: ${res.error}` };
    }
    envelopes.push(res.value);
  }

  if (input.cursor !== undefined && typeof input.cursor !== "string") {
    return { ok: false, error: "Invalid cursor in SyncDelta" };
  }

  const value: SyncDelta = {
    device_id: input.device_id,
    created_at: new Date(Date.parse(input.created_at)).toISOString(),
    envelopes,
  };
  if (input.cursor !== undefined) {
    value.cursor = input.cursor;
  }
  return { ok: true, value };
}

export function createSyncDelta(
  input: Omit<SyncDelta, "created_at"> & { created_at?: string }
): SyncDelta {
  const candidate = {
    ...input,
    created_at: input.created_at ?? new Date().toISOString(),
  };
  const checked = validateSyncDelta(candidate);
  if (!checked.ok) {
    throw new Error(checked.error);
  }
  return checked.value;
}

/* -------------------------------------------------------------------------- */
/* Conflict Detection & Keep-Both Resolution                                  */
/* -------------------------------------------------------------------------- */

export function detectSyncConflict(
  local: SyncVersionRef,
  remote: SyncVersionRef
): SyncConflictResult {
  if (local.revision === remote.revision) {
    if (local.version_digest === remote.version_digest) {
      return {
        hasConflict: false,
        status: "in_sync",
        reason: "Both versions share the same revision and version_digest",
      };
    }
    return {
      hasConflict: true,
      status: "conflict_same_revision",
      reason: "Same revision has divergent version_digest values",
    };
  }

  if (remote.revision > local.revision) {
    if (remote.base_revision !== undefined) {
      if (remote.base_revision < local.revision) {
        return {
          hasConflict: true,
          status: "conflict_diverged",
          reason: "Remote revision forked from an older base than local revision",
        };
      }
      if (
        remote.base_revision === local.revision &&
        remote.base_digest !== undefined &&
        remote.base_digest !== local.version_digest
      ) {
        return {
          hasConflict: true,
          status: "conflict_diverged",
          reason: "Remote base_digest does not match local version_digest",
        };
      }
    } else if (
      remote.base_digest !== undefined &&
      remote.base_digest !== local.version_digest
    ) {
      return {
        hasConflict: true,
        status: "conflict_diverged",
        reason: "Remote base_digest does not match local version_digest",
      };
    }
    return {
      hasConflict: false,
      status: "remote_ahead",
      reason: "Remote version is a clean fast-forward ahead of local",
    };
  }

  // local.revision > remote.revision
  if (local.base_revision !== undefined) {
    if (local.base_revision < remote.revision) {
      return {
        hasConflict: true,
        status: "conflict_diverged",
        reason: "Local revision forked from an older base than remote revision",
      };
    }
    if (
      local.base_revision === remote.revision &&
      local.base_digest !== undefined &&
      local.base_digest !== remote.version_digest
    ) {
      return {
        hasConflict: true,
        status: "conflict_diverged",
        reason: "Local base_digest does not match remote version_digest",
      };
    }
  } else if (
    local.base_digest !== undefined &&
    local.base_digest !== remote.version_digest
  ) {
    return {
      hasConflict: true,
      status: "conflict_diverged",
      reason: "Local base_digest does not match remote version_digest",
    };
  }

  return {
    hasConflict: false,
    status: "local_ahead",
    reason: "Local version is a clean fast-forward ahead of remote",
  };
}

function buildConflictCopyId(sourceId: string, remoteId: string): string {
  syncIdSeq += 1;
  const cleaned = sourceId.replace(/[^A-Za-z0-9_-]/g, "_").replace(/^_+|_+$/g, "") || "paper";
  const suffix = `_c_${Date.now().toString(36)}_${syncIdSeq.toString(36)}`;
  const maxPrefixLen = Math.max(1, 64 - suffix.length);
  let candidate = `${cleaned.slice(0, maxPrefixLen)}${suffix}`;
  if (candidate === remoteId) {
    const altSuffix = `_c2_${syncIdSeq.toString(36)}`;
    candidate = `${cleaned.slice(0, Math.max(1, 64 - altSuffix.length))}${altSuffix}`;
  }
  return candidate.slice(0, 64);
}

export function resolveConflictKeepBoth(
  localDoc: PaperDocument,
  remoteDoc: PaperDocument,
  options?: { now?: string; copySuffix?: string; copyId?: string }
): KeepBothConflictResolution {
  const canonicalRemote = cloneJson(remoteDoc);
  const localCopy = cloneJson(localDoc);

  let localCopyId: string;
  if (options?.copyId !== undefined) {
    if (!isValidSyncId(options.copyId)) {
      throw new Error(`Invalid copyId: must match ${SYNC_ID_PATTERN}`);
    }
    if (options.copyId === canonicalRemote.meta.id) {
      throw new Error("copyId must differ from remote document id");
    }
    localCopyId = options.copyId;
  } else {
    localCopyId = buildConflictCopyId(localDoc.meta.id || "paper", canonicalRemote.meta.id);
  }

  const suffix = options?.copySuffix ?? "（冲突副本）";
  const currentTitle = localCopy.meta.title || "未命名试卷";
  const nextTitle = currentTitle.endsWith(suffix) ? currentTitle : `${currentTitle}${suffix}`;

  localCopy.meta = {
    ...localCopy.meta,
    id: localCopyId,
    title: nextTitle,
    updated_at: options?.now ?? new Date().toISOString(),
  };

  return {
    canonicalRemote,
    localCopy,
    localCopyId,
  };
}

/* -------------------------------------------------------------------------- */
/* OfflineOutbox pure state machine                                           */
/* -------------------------------------------------------------------------- */

export function createOfflineOutbox(items: OutboxItem[] = []): OfflineOutboxState {
  return {
    items: items.map((item) => ({ ...item })),
  };
}

export function enqueueOutboxChange(
  state: OfflineOutboxState,
  input: EnqueueOutboxInput
): OfflineOutboxState {
  const envelope = createSyncEnvelope({
    paper_id: input.paper_id,
    revision: input.revision,
    version_digest: input.version_digest,
    updated_at: input.updated_at,
    device_id: input.device_id,
    op: input.op,
    base_revision: input.base_revision,
    base_digest: input.base_digest,
  });

  const nextRetryAt =
    input.next_retry_at && isIsoDateString(input.next_retry_at)
      ? new Date(Date.parse(input.next_retry_at)).toISOString()
      : envelope.updated_at;

  const existingIdx = state.items.findIndex((item) => item.paper_id === envelope.paper_id);
  if (existingIdx === -1) {
    const newItem: OutboxItem = {
      paper_id: envelope.paper_id,
      revision: envelope.revision,
      version_digest: envelope.version_digest,
      updated_at: envelope.updated_at,
      device_id: envelope.device_id,
      op: envelope.op,
      attempt_count: 0,
      next_retry_at: nextRetryAt,
    };
    if (envelope.base_revision !== undefined) {
      newItem.base_revision = envelope.base_revision;
    }
    if (envelope.base_digest !== undefined) {
      newItem.base_digest = envelope.base_digest;
    }
    return {
      items: [...state.items, newItem],
    };
  }

  const existing = state.items[existingIdx];
  if (envelope.revision < existing.revision) {
    return state;
  }

  const merged: OutboxItem = {
    paper_id: envelope.paper_id,
    revision: envelope.revision,
    version_digest: envelope.version_digest,
    updated_at: envelope.updated_at,
    device_id: envelope.device_id,
    op: envelope.op,
    attempt_count: 0,
    next_retry_at: nextRetryAt,
  };

  const baseRevision = existing.base_revision ?? envelope.base_revision;
  const baseDigest = existing.base_digest ?? envelope.base_digest;
  if (baseRevision !== undefined) {
    merged.base_revision = baseRevision;
  }
  if (baseDigest !== undefined) {
    merged.base_digest = baseDigest;
  }

  const nextItems = state.items.map((item, idx) => (idx === existingIdx ? merged : item));
  return { items: nextItems };
}

export function markOutboxAttemptFailed(
  state: OfflineOutboxState,
  paperId: string,
  errorMessage: string,
  options?: MarkOutboxFailedOptions
): OfflineOutboxState {
  const existingIdx = state.items.findIndex((item) => item.paper_id === paperId);
  if (existingIdx === -1) {
    return state;
  }

  const nowMs = parseTimestampMs(options?.now ?? Date.now());
  if (nowMs === null) {
    throw new Error("Invalid now timestamp for markOutboxAttemptFailed");
  }
  const baseBackoffMs = options?.baseBackoffMs ?? DEFAULT_OUTBOX_BASE_BACKOFF_MS;
  const maxBackoffMs = options?.maxBackoffMs ?? DEFAULT_OUTBOX_MAX_BACKOFF_MS;

  const existing = state.items[existingIdx];
  const nextAttempts = existing.attempt_count + 1;
  const delayMs = Math.min(maxBackoffMs, baseBackoffMs * Math.pow(2, nextAttempts - 1));

  const updated: OutboxItem = {
    ...existing,
    attempt_count: nextAttempts,
    last_error: errorMessage,
    next_retry_at: new Date(nowMs + delayMs).toISOString(),
  };

  return {
    items: state.items.map((item, idx) => (idx === existingIdx ? updated : item)),
  };
}

export function listReadyOutboxItems(
  state: OfflineOutboxState,
  now: number | string | Date = Date.now()
): OutboxItem[] {
  const nowMs = parseTimestampMs(now);
  if (nowMs === null) {
    return [];
  }
  return state.items
    .filter((item) => {
      const retryMs = parseTimestampMs(item.next_retry_at);
      return retryMs !== null && retryMs <= nowMs;
    })
    .sort((a, b) => {
      const cmp = a.updated_at.localeCompare(b.updated_at);
      if (cmp !== 0) return cmp;
      return a.paper_id.localeCompare(b.paper_id);
    });
}

export function ackOutboxItem(
  state: OfflineOutboxState,
  paperId: string,
  ackedRevision: number
): OfflineOutboxState {
  const existing = state.items.find((item) => item.paper_id === paperId);
  if (!existing) {
    return state;
  }
  if (ackedRevision < existing.revision) {
    return state;
  }
  return {
    items: state.items.filter((item) => item.paper_id !== paperId),
  };
}
