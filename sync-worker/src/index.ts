/**
 * TutorOS Paper Cloudflare Workers Sync API.
 * Zero external runtime dependencies; reuses protocol helpers from @tutoros-paper/core.
 */

import {
  DEFAULT_PAIRING_TTL_MS,
  detectSyncConflict,
  isValidSyncId,
  PAIRING_CODE_PATTERN,
  validatePairingPayload,
  validateSyncDelta,
  validateSyncEnvelope,
  type PairingPayload,
  type SyncEnvelope,
  type SyncOp,
} from "../../packages/paper-core/src/sync.ts";
import type { PaperDocument } from "../../packages/paper-core/src/types.ts";

/* -------------------------------------------------------------------------- */
/* Minimal Cloudflare D1 / R2 binding interfaces (zero external dependencies) */
/* -------------------------------------------------------------------------- */

export interface D1ResultMetaLike {
  changes?: number;
  last_row_id?: number;
}

export interface D1ResultLike<T = Record<string, unknown>> {
  results?: T[];
  success?: boolean;
  meta?: D1ResultMetaLike;
}

export interface D1PreparedStatementLike {
  bind(...values: unknown[]): D1PreparedStatementLike;
  first<T = Record<string, unknown>>(): Promise<T | null>;
  all<T = Record<string, unknown>>(): Promise<D1ResultLike<T>>;
  run(): Promise<D1ResultLike>;
}

export interface D1DatabaseLike {
  prepare(query: string): D1PreparedStatementLike;
  batch?<T = Record<string, unknown>>(
    statements: D1PreparedStatementLike[]
  ): Promise<D1ResultLike<T>[]>;
}

export interface R2HttpMetadataLike {
  contentType?: string;
}

export interface R2ObjectBodyLike {
  arrayBuffer(): Promise<ArrayBuffer>;
  httpMetadata?: R2HttpMetadataLike;
  etag?: string;
  size?: number;
}

export interface R2PutOptionsLike {
  httpMetadata?: R2HttpMetadataLike;
}

export interface R2BucketLike {
  get(key: string): Promise<R2ObjectBodyLike | null>;
  put(
    key: string,
    value: ArrayBuffer | Uint8Array,
    options?: R2PutOptionsLike
  ): Promise<unknown>;
  delete?(key: string): Promise<void>;
}

export interface SyncWorkerEnv {
  DB: D1DatabaseLike;
  ASSETS: R2BucketLike;
  CORS_ALLOW_ORIGIN?: string;
  PAIRING_TTL_MS?: string;
  DEFAULT_ENDPOINT_HINT?: string;
  NOW?: () => number;
}

/* -------------------------------------------------------------------------- */
/* DB row types                                                               */
/* -------------------------------------------------------------------------- */

interface DeviceRow {
  device_id: string;
  name: string | null;
  token_hash: string;
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
}

interface PairingCodeRow {
  code_hash: string;
  created_by_device_id: string;
  endpoint_hint: string | null;
  issued_at: string;
  expires_at: string;
  used_at: string | null;
  claimed_by_device_id: string | null;
}

interface PaperMetaRow {
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: SyncOp;
  document_json: string | null;
  r2_key: string | null;
  last_seq: number;
}

interface SyncLogRow {
  seq: number;
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: SyncOp;
  base_revision: number | null;
  base_digest: string | null;
  document_json: string | null;
  created_at: string;
}

interface SyncConflictDetail {
  paper_id: string;
  status: string;
  reason: string;
  incoming: {
    revision: number;
    version_digest: string;
    base_revision?: number;
    base_digest?: string;
    op: SyncOp;
  };
  current: SyncEnvelope;
}

/* -------------------------------------------------------------------------- */
/* Constants & helpers                                                        */
/* -------------------------------------------------------------------------- */

const SHA256_HEX_PATTERN = /^[0-9a-f]{64}$/;
const NON_NEG_INT_PATTERN = /^\d+$/;
const PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // 32 chars (exact divisor of 256)
const MAX_PAIRING_TTL_MS = 24 * 60 * 60 * 1000;
const DEFAULT_PULL_LIMIT = 100;
const MAX_PULL_LIMIT = 500;
const MAX_DEVICE_NAME_LEN = 120;

function nowMs(env: SyncWorkerEnv): number {
  return env.NOW ? env.NOW() : Date.now();
}

function nowIso(env: SyncWorkerEnv): string {
  return new Date(nowMs(env)).toISOString();
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function resolveCorsOrigin(request: Request, env: SyncWorkerEnv): string {
  const configured = env.CORS_ALLOW_ORIGIN?.trim();
  if (!configured || configured === "*") {
    return "*";
  }
  const reqOrigin = request.headers.get("origin")?.trim();
  const allowed = configured
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  if (reqOrigin && allowed.includes(reqOrigin)) {
    return reqOrigin;
  }
  return allowed[0] ?? "*";
}

function buildCorsHeaders(request: Request, env: SyncWorkerEnv): Headers {
  const headers = new Headers();
  const origin = resolveCorsOrigin(request, env);
  headers.set("Access-Control-Allow-Origin", origin);
  if (origin !== "*") {
    headers.set("Vary", "Origin");
  }
  headers.set("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS");
  headers.set("Access-Control-Allow-Headers", "Content-Type, Authorization");
  headers.set("Access-Control-Max-Age", "86400");
  return headers;
}

function jsonResponse(
  request: Request,
  env: SyncWorkerEnv,
  body: unknown,
  status = 200
): Response {
  const headers = buildCorsHeaders(request, env);
  headers.set("Content-Type", "application/json; charset=utf-8");
  headers.set("Cache-Control", "no-store");
  return new Response(JSON.stringify(body), { status, headers });
}

function errorResponse(
  request: Request,
  env: SyncWorkerEnv,
  status: number,
  code: string,
  error: string,
  extra?: Record<string, unknown>
): Response {
  return jsonResponse(
    request,
    env,
    { ok: false, code, error, ...(extra ?? {}) },
    status
  );
}

function bytesToHex(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; i += 1) {
    out += bytes[i].toString(16).padStart(2, "0");
  }
  return out;
}

function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

async function sha256Hex(input: string | Uint8Array): Promise<string> {
  const data =
    typeof input === "string"
      ? new TextEncoder().encode(input)
      : input;
  const copy = new Uint8Array(data.byteLength);
  copy.set(data);
  const digest = await crypto.subtle.digest("SHA-256", copy);
  return bytesToHex(new Uint8Array(digest));
}

function timingSafeEqualString(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

function generateBearerToken(): string {
  const buf = new Uint8Array(32);
  crypto.getRandomValues(buf);
  return `tp_${bytesToBase64Url(buf)}`;
}

function generateCsprngPairingCode(): string {
  const buf = new Uint8Array(8);
  crypto.getRandomValues(buf);
  let raw = "";
  for (let i = 0; i < 8; i += 1) {
    // 256 % 32 === 0 -> uniform, zero modulo bias.
    raw += PAIRING_ALPHABET[buf[i] & 31];
  }
  return `${raw.slice(0, 4)}-${raw.slice(4, 8)}`;
}

function generateCsprngDeviceId(prefix = "dev"): string {
  const safePrefix = prefix.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 16) || "dev";
  const buf = new Uint8Array(12);
  crypto.getRandomValues(buf);
  return `${safePrefix}_${bytesToHex(buf)}`.slice(0, 64);
}

function normalizeDeviceName(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  return trimmed.slice(0, MAX_DEVICE_NAME_LEN);
}

async function parseJsonBody(
  request: Request,
  options?: { allowEmpty?: boolean }
): Promise<{ ok: true; value: unknown } | { ok: false; error: string }> {
  const raw = await request.text();
  if (raw.trim().length === 0) {
    if (options?.allowEmpty) {
      return { ok: true, value: {} };
    }
    return { ok: false, error: "Request body must be valid JSON" };
  }
  try {
    return { ok: true, value: JSON.parse(raw) };
  } catch {
    return { ok: false, error: "Malformed JSON request body" };
  }
}

function extractBearerToken(request: Request): string | null {
  const auth = request.headers.get("authorization");
  if (!auth) return null;
  const match = /^Bearer\s+(\S+)$/i.exec(auth.trim());
  if (!match) return null;
  const token = match[1];
  if (token.length < 16 || token.length > 512) return null;
  return token;
}

async function authenticateDevice(
  request: Request,
  env: SyncWorkerEnv
): Promise<
  | { ok: true; device: DeviceRow }
  | { ok: false; status: 401; code: string; error: string }
> {
  const token = extractBearerToken(request);
  if (!token) {
    return {
      ok: false,
      status: 401,
      code: "UNAUTHORIZED",
      error: "Missing or malformed Bearer token",
    };
  }
  const tokenHash = await sha256Hex(token);
  const row = await env.DB.prepare(
    "SELECT device_id, name, token_hash, created_at, last_seen_at, revoked_at FROM devices WHERE token_hash = ?"
  )
    .bind(tokenHash)
    .first<DeviceRow>();

  if (!row || !timingSafeEqualString(row.token_hash, tokenHash)) {
    return {
      ok: false,
      status: 401,
      code: "UNAUTHORIZED",
      error: "Invalid device token",
    };
  }

  if (row.revoked_at !== null && row.revoked_at !== undefined) {
    return {
      ok: false,
      status: 401,
      code: "DEVICE_REVOKED",
      error: "Device token has been revoked",
    };
  }

  const ts = nowIso(env);
  await env.DB.prepare("UPDATE devices SET last_seen_at = ? WHERE device_id = ?")
    .bind(ts, row.device_id)
    .run();

  return { ok: true, device: { ...row, last_seen_at: ts } };
}

function rowToSyncEnvelope(
  row: Pick<
    PaperMetaRow | SyncLogRow,
    "paper_id" | "revision" | "version_digest" | "updated_at" | "device_id" | "op" | "document_json"
  > & { base_revision?: number | null; base_digest?: string | null }
): SyncEnvelope {
  const env: SyncEnvelope = {
    paper_id: row.paper_id,
    revision: row.revision,
    version_digest: row.version_digest,
    updated_at: row.updated_at,
    device_id: row.device_id,
    op: row.op,
  };
  if (row.base_revision !== null && row.base_revision !== undefined) {
    env.base_revision = row.base_revision;
  }
  if (row.base_digest !== null && row.base_digest !== undefined) {
    env.base_digest = row.base_digest;
  }
  if (row.op === "upsert" && row.document_json) {
    env.document = JSON.parse(row.document_json) as PaperDocument;
  }
  return env;
}

function parsePairingTtlMs(raw: unknown, env: SyncWorkerEnv): number | null {
  if (raw === undefined) {
    const envTtl = env.PAIRING_TTL_MS ? Number(env.PAIRING_TTL_MS) : DEFAULT_PAIRING_TTL_MS;
    if (!Number.isFinite(envTtl) || envTtl <= 0) return DEFAULT_PAIRING_TTL_MS;
    return Math.min(Math.floor(envTtl), MAX_PAIRING_TTL_MS);
  }
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0 || raw > MAX_PAIRING_TTL_MS) {
    return null;
  }
  return Math.floor(raw);
}

/* -------------------------------------------------------------------------- */
/* Route handlers                                                             */
/* -------------------------------------------------------------------------- */

async function handlePairCreate(
  request: Request,
  env: SyncWorkerEnv
): Promise<Response> {
  const parsed = await parseJsonBody(request, { allowEmpty: true });
  if (!parsed.ok) {
    return errorResponse(request, env, 400, "INVALID_JSON", parsed.error);
  }
  if (!isRecord(parsed.value)) {
    return errorResponse(request, env, 400, "INVALID_BODY", "Request body must be a JSON object");
  }
  const body = parsed.value;

  const ttlMs = parsePairingTtlMs(body.ttl_ms, env);
  if (ttlMs === null) {
    return errorResponse(
      request,
      env,
      400,
      "INVALID_TTL",
      `ttl_ms must be a positive number <= ${MAX_PAIRING_TTL_MS}`
    );
  }

  let endpointHint: string | undefined;
  if (body.endpoint_hint !== undefined) {
    if (typeof body.endpoint_hint !== "string") {
      return errorResponse(request, env, 400, "INVALID_ENDPOINT_HINT", "endpoint_hint must be a string");
    }
    endpointHint = body.endpoint_hint.trim();
  } else if (env.DEFAULT_ENDPOINT_HINT) {
    endpointHint = env.DEFAULT_ENDPOINT_HINT.trim();
  }

  const totalCountRow = await env.DB.prepare(
    "SELECT COUNT(*) AS cnt FROM devices"
  ).first<{ cnt: number }>();
  const totalCount = Number(totalCountRow?.cnt ?? 0);

  let ownerDeviceId: string;
  let bootstrapToken: string | undefined;
  const tsMs = nowMs(env);
  const tsIso = new Date(tsMs).toISOString();

  if (totalCount > 0) {
    const auth = await authenticateDevice(request, env);
    if (!auth.ok) {
      return errorResponse(request, env, auth.status, auth.code, auth.error);
    }
    ownerDeviceId = auth.device.device_id;
  } else {
    if (body.device_id !== undefined) {
      if (!isValidSyncId(body.device_id)) {
        return errorResponse(request, env, 400, "INVALID_DEVICE_ID", "Invalid device_id format");
      }
      ownerDeviceId = body.device_id;
    } else {
      ownerDeviceId = generateCsprngDeviceId("dev");
    }

    const existing = await env.DB.prepare(
      "SELECT device_id FROM devices WHERE device_id = ?"
    )
      .bind(ownerDeviceId)
      .first<{ device_id: string }>();
    if (existing) {
      return errorResponse(
        request,
        env,
        409,
        "DEVICE_ID_EXISTS",
        "device_id already exists"
      );
    }

    bootstrapToken = generateBearerToken();
    const tokenHash = await sha256Hex(bootstrapToken);
    const deviceName = normalizeDeviceName(body.device_name);

    await env.DB.prepare(
      "INSERT INTO devices (device_id, name, token_hash, created_at, last_seen_at, revoked_at) VALUES (?, ?, ?, ?, ?, NULL)"
    )
      .bind(ownerDeviceId, deviceName, tokenHash, tsIso, tsIso)
      .run();
  }

  const pairingCode = generateCsprngPairingCode();
  const payloadCandidate: PairingPayload = {
    pairing_code: pairingCode,
    device_id: ownerDeviceId,
    issued_at: tsIso,
    expires_at: new Date(tsMs + ttlMs).toISOString(),
  };
  if (endpointHint !== undefined) {
    payloadCandidate.endpoint_hint = endpointHint;
  }

  const checked = validatePairingPayload(payloadCandidate);
  if (!checked.ok) {
    return errorResponse(request, env, 400, "INVALID_PAIRING_PAYLOAD", checked.error);
  }
  const pairing = checked.value;
  const codeHash = await sha256Hex(pairing.pairing_code);

  await env.DB.prepare(
    "INSERT INTO pairing_codes (code_hash, created_by_device_id, endpoint_hint, issued_at, expires_at, used_at, claimed_by_device_id) VALUES (?, ?, ?, ?, ?, NULL, NULL)"
  )
    .bind(
      codeHash,
      pairing.device_id,
      pairing.endpoint_hint ?? null,
      pairing.issued_at,
      pairing.expires_at
    )
    .run();

  const responseBody: Record<string, unknown> = {
    ...pairing,
    bootstrapped: bootstrapToken !== undefined,
  };
  if (bootstrapToken !== undefined) {
    responseBody.device_token = bootstrapToken;
  }
  return jsonResponse(request, env, responseBody, 200);
}

async function handlePairClaim(
  request: Request,
  env: SyncWorkerEnv
): Promise<Response> {
  const parsed = await parseJsonBody(request);
  if (!parsed.ok) {
    return errorResponse(request, env, 400, "INVALID_JSON", parsed.error);
  }
  if (!isRecord(parsed.value)) {
    return errorResponse(request, env, 400, "INVALID_BODY", "Request body must be a JSON object");
  }
  const body = parsed.value;

  const normalizedCode =
    typeof body.pairing_code === "string"
      ? body.pairing_code.trim().toUpperCase()
      : "";
  if (!PAIRING_CODE_PATTERN.test(normalizedCode)) {
    return errorResponse(
      request,
      env,
      400,
      "INVALID_PAIRING_CODE",
      "Invalid pairing_code format"
    );
  }

  let newDeviceId: string;
  if (body.device_id !== undefined) {
    if (!isValidSyncId(body.device_id)) {
      return errorResponse(request, env, 400, "INVALID_DEVICE_ID", "Invalid device_id format");
    }
    newDeviceId = body.device_id;
  } else {
    newDeviceId = generateCsprngDeviceId("dev");
  }

  const codeHash = await sha256Hex(normalizedCode);
  const row = await env.DB.prepare(
    "SELECT code_hash, created_by_device_id, endpoint_hint, issued_at, expires_at, used_at, claimed_by_device_id FROM pairing_codes WHERE code_hash = ?"
  )
    .bind(codeHash)
    .first<PairingCodeRow>();

  if (!row || !timingSafeEqualString(row.code_hash, codeHash)) {
    return errorResponse(request, env, 404, "PAIRING_NOT_FOUND", "Pairing code not found");
  }

  if (row.used_at !== null && row.used_at !== undefined) {
    return errorResponse(
      request,
      env,
      410,
      "PAIRING_USED",
      "Pairing code has already been used"
    );
  }

  const tsMs = nowMs(env);
  const expiresMs = Date.parse(row.expires_at);
  if (!Number.isFinite(expiresMs) || tsMs >= expiresMs) {
    return errorResponse(
      request,
      env,
      410,
      "PAIRING_EXPIRED",
      "Pairing code has expired"
    );
  }

  const existingDevice = await env.DB.prepare(
    "SELECT device_id FROM devices WHERE device_id = ?"
  )
    .bind(newDeviceId)
    .first<{ device_id: string }>();
  if (existingDevice) {
    return errorResponse(
      request,
      env,
      409,
      "DEVICE_ID_EXISTS",
      "device_id already exists"
    );
  }

  const tsIso = new Date(tsMs).toISOString();
  const markUsed = await env.DB.prepare(
    "UPDATE pairing_codes SET used_at = ?, claimed_by_device_id = ? WHERE code_hash = ? AND used_at IS NULL"
  )
    .bind(tsIso, newDeviceId, codeHash)
    .run();

  if (markUsed.meta?.changes !== undefined && markUsed.meta.changes !== 1) {
    return errorResponse(
      request,
      env,
      410,
      "PAIRING_USED",
      "Pairing code has already been used"
    );
  }

  const deviceToken = generateBearerToken();
  const tokenHash = await sha256Hex(deviceToken);
  const deviceName = normalizeDeviceName(body.device_name);

  await env.DB.prepare(
    "INSERT INTO devices (device_id, name, token_hash, created_at, last_seen_at, revoked_at) VALUES (?, ?, ?, ?, ?, NULL)"
  )
    .bind(newDeviceId, deviceName, tokenHash, tsIso, tsIso)
    .run();

  return jsonResponse(request, env, {
    device_id: newDeviceId,
    device_token: deviceToken,
    name: deviceName,
    created_at: tsIso,
    paired_from_device_id: row.created_by_device_id,
    ...(row.endpoint_hint ? { endpoint_hint: row.endpoint_hint } : {}),
  });
}

async function handleDevicesList(
  request: Request,
  env: SyncWorkerEnv
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  const res = await env.DB.prepare(
    "SELECT device_id, name, created_at, last_seen_at, revoked_at FROM devices ORDER BY created_at ASC"
  ).all<Omit<DeviceRow, "token_hash">>();

  const rows = res.results ?? [];
  const devices = rows.map((r) => ({
    device_id: r.device_id,
    name: r.name ?? null,
    created_at: r.created_at,
    last_seen_at: r.last_seen_at ?? null,
    revoked_at: r.revoked_at ?? null,
    active: r.revoked_at === null || r.revoked_at === undefined,
  }));

  return jsonResponse(request, env, { devices });
}

async function handleDeviceRevoke(
  request: Request,
  env: SyncWorkerEnv,
  rawDeviceId: string
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  const targetId = decodeURIComponent(rawDeviceId);
  if (!isValidSyncId(targetId)) {
    return errorResponse(request, env, 400, "INVALID_DEVICE_ID", "Invalid device_id format");
  }

  const existing = await env.DB.prepare(
    "SELECT device_id, revoked_at FROM devices WHERE device_id = ?"
  )
    .bind(targetId)
    .first<{ device_id: string; revoked_at: string | null }>();

  if (!existing) {
    return errorResponse(request, env, 404, "DEVICE_NOT_FOUND", "Device not found");
  }

  const revokedAt = existing.revoked_at ?? nowIso(env);
  if (existing.revoked_at === null || existing.revoked_at === undefined) {
    await env.DB.prepare("UPDATE devices SET revoked_at = ? WHERE device_id = ?")
      .bind(revokedAt, targetId)
      .run();
  }

  return jsonResponse(request, env, {
    device_id: targetId,
    revoked_at: revokedAt,
    revoked: true,
  });
}

async function handleSyncPull(
  request: Request,
  env: SyncWorkerEnv,
  url: URL
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  const rawCursor = url.searchParams.get("cursor");
  let cursor = 0;
  if (rawCursor !== null && rawCursor.trim() !== "") {
    const trimmed = rawCursor.trim();
    if (!NON_NEG_INT_PATTERN.test(trimmed)) {
      return errorResponse(
        request,
        env,
        400,
        "INVALID_CURSOR",
        "cursor must be a non-negative integer"
      );
    }
    const parsed = Number(trimmed);
    if (!Number.isSafeInteger(parsed) || parsed < 0) {
      return errorResponse(
        request,
        env,
        400,
        "INVALID_CURSOR",
        "cursor must be a safe non-negative integer"
      );
    }
    cursor = parsed;
  }

  const rawLimit = url.searchParams.get("limit");
  let limit = DEFAULT_PULL_LIMIT;
  if (rawLimit !== null && rawLimit.trim() !== "") {
    const trimmed = rawLimit.trim();
    if (!NON_NEG_INT_PATTERN.test(trimmed)) {
      return errorResponse(
        request,
        env,
        400,
        "INVALID_LIMIT",
        `limit must be an integer between 1 and ${MAX_PULL_LIMIT}`
      );
    }
    const parsed = Number(trimmed);
    if (!Number.isSafeInteger(parsed) || parsed < 1 || parsed > MAX_PULL_LIMIT) {
      return errorResponse(
        request,
        env,
        400,
        "INVALID_LIMIT",
        `limit must be an integer between 1 and ${MAX_PULL_LIMIT}`
      );
    }
    limit = parsed;
  }

  const res = await env.DB.prepare(
    "SELECT seq, paper_id, revision, version_digest, updated_at, device_id, op, base_revision, base_digest, document_json, created_at FROM sync_log WHERE seq > ? ORDER BY seq ASC LIMIT ?"
  )
    .bind(cursor, limit + 1)
    .all<SyncLogRow>();

  const rows = res.results ?? [];
  const hasMore = rows.length > limit;
  const pageRows = hasMore ? rows.slice(0, limit) : rows;
  const envelopes = pageRows.map((row) => rowToSyncEnvelope(row));
  const nextCursor =
    pageRows.length > 0
      ? String(pageRows[pageRows.length - 1].seq)
      : String(cursor);

  return jsonResponse(request, env, {
    device_id: auth.device.device_id,
    created_at: nowIso(env),
    cursor: nextCursor,
    next_cursor: nextCursor,
    has_more: hasMore,
    envelopes,
  });
}

async function getLatestCursor(env: SyncWorkerEnv): Promise<string> {
  const row = await env.DB.prepare(
    "SELECT MAX(seq) AS max_seq FROM sync_log"
  ).first<{ max_seq: number | null }>();
  const maxSeq = Number(row?.max_seq ?? 0);
  return String(Number.isFinite(maxSeq) && maxSeq > 0 ? maxSeq : 0);
}

function parsePushEnvelopes(
  body: unknown
): { ok: true; envelopes: SyncEnvelope[] } | { ok: false; error: string } {
  if (!isRecord(body)) {
    return { ok: false, error: "Request body must be a SyncEnvelope or SyncDelta object" };
  }

  if ("envelopes" in body) {
    if ("created_at" in body && "device_id" in body) {
      const checkedDelta = validateSyncDelta(body);
      if (!checkedDelta.ok) {
        return checkedDelta;
      }
      if (checkedDelta.value.envelopes.length === 0) {
        return { ok: false, error: "envelopes must not be empty" };
      }
      return { ok: true, envelopes: checkedDelta.value.envelopes };
    }

    if (!Array.isArray(body.envelopes) || body.envelopes.length === 0) {
      return { ok: false, error: "envelopes must be a non-empty array" };
    }

    const envelopes: SyncEnvelope[] = [];
    for (let i = 0; i < body.envelopes.length; i += 1) {
      const checked = validateSyncEnvelope(body.envelopes[i]);
      if (!checked.ok) {
        return { ok: false, error: `Invalid envelope at index ${i}: ${checked.error}` };
      }
      envelopes.push(checked.value);
    }
    return { ok: true, envelopes };
  }

  const checkedSingle = validateSyncEnvelope(body);
  if (!checkedSingle.ok) {
    return checkedSingle;
  }
  return { ok: true, envelopes: [checkedSingle.value] };
}

function checkServerConflict(
  current: PaperMetaRow,
  incoming: SyncEnvelope
): { action: "idempotent" | "apply" } | { action: "conflict"; detail: SyncConflictDetail } {
  const result = detectSyncConflict(
    {
      revision: current.revision,
      version_digest: current.version_digest,
    },
    {
      revision: incoming.revision,
      version_digest: incoming.version_digest,
      base_revision: incoming.base_revision,
      base_digest: incoming.base_digest,
    }
  );

  if (result.status === "in_sync") {
    return { action: "idempotent" };
  }

  if (result.hasConflict) {
    return {
      action: "conflict",
      detail: {
        paper_id: incoming.paper_id,
        status: result.status,
        reason: result.reason,
        incoming: {
          revision: incoming.revision,
          version_digest: incoming.version_digest,
          ...(incoming.base_revision !== undefined
            ? { base_revision: incoming.base_revision }
            : {}),
          ...(incoming.base_digest !== undefined
            ? { base_digest: incoming.base_digest }
            : {}),
          op: incoming.op,
        },
        current: rowToSyncEnvelope(current),
      },
    };
  }

  if (result.status === "local_ahead") {
    return {
      action: "conflict",
      detail: {
        paper_id: incoming.paper_id,
        status: "conflict_stale_revision",
        reason: `Incoming revision ${incoming.revision} is behind server revision ${current.revision}`,
        incoming: {
          revision: incoming.revision,
          version_digest: incoming.version_digest,
          ...(incoming.base_revision !== undefined
            ? { base_revision: incoming.base_revision }
            : {}),
          ...(incoming.base_digest !== undefined
            ? { base_digest: incoming.base_digest }
            : {}),
          op: incoming.op,
        },
        current: rowToSyncEnvelope(current),
      },
    };
  }

  // remote_ahead: ensure optional base_revision doesn't claim a future revision
  if (
    incoming.base_revision !== undefined &&
    incoming.base_revision !== current.revision
  ) {
    return {
      action: "conflict",
      detail: {
        paper_id: incoming.paper_id,
        status: "conflict_diverged",
        reason: `Incoming base_revision ${incoming.base_revision} does not match server revision ${current.revision}`,
        incoming: {
          revision: incoming.revision,
          version_digest: incoming.version_digest,
          base_revision: incoming.base_revision,
          ...(incoming.base_digest !== undefined
            ? { base_digest: incoming.base_digest }
            : {}),
          op: incoming.op,
        },
        current: rowToSyncEnvelope(current),
      },
    };
  }

  return { action: "apply" };
}

function isUniqueConstraintError(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err);
  return /UNIQUE constraint failed|PRIMARY KEY constraint failed|SQLITE_CONSTRAINT/i.test(
    msg
  );
}

async function resolveCasConflictResponse(
  request: Request,
  env: SyncWorkerEnv,
  envelope: SyncEnvelope,
  acceptedResults: Array<{
    paper_id: string;
    revision: number;
    version_digest: string;
    op: SyncOp;
    status: "accepted" | "idempotent";
    seq: number;
  }>
): Promise<
  | { idempotent: true; seq: number }
  | { idempotent: false; response: Response }
> {
  const latest = await env.DB.prepare(
    "SELECT paper_id, revision, version_digest, updated_at, device_id, op, document_json, r2_key, last_seq FROM papers_meta WHERE paper_id = ?"
  )
    .bind(envelope.paper_id)
    .first<PaperMetaRow>();

  if (!latest) {
    return {
      idempotent: false,
      response: errorResponse(
        request,
        env,
        409,
        "SYNC_CONFLICT",
        "Concurrent modification detected; please retry",
        {
          paper_id: envelope.paper_id,
          status: "conflict_diverged",
          accepted: acceptedResults.filter((r) => r.status === "accepted").length,
          results: acceptedResults,
        }
      ),
    };
  }

  const decision = checkServerConflict(latest, envelope);
  if (decision.action === "idempotent") {
    return { idempotent: true, seq: latest.last_seq };
  }

  const detail: SyncConflictDetail =
    decision.action === "conflict"
      ? decision.detail
      : {
          paper_id: envelope.paper_id,
          status: "conflict_diverged",
          reason: "Concurrent modification detected while applying update",
          incoming: {
            revision: envelope.revision,
            version_digest: envelope.version_digest,
            ...(envelope.base_revision !== undefined
              ? { base_revision: envelope.base_revision }
              : {}),
            ...(envelope.base_digest !== undefined
              ? { base_digest: envelope.base_digest }
              : {}),
            op: envelope.op,
          },
          current: rowToSyncEnvelope(latest),
        };

  return {
    idempotent: false,
    response: errorResponse(
      request,
      env,
      409,
      "SYNC_CONFLICT",
      detail.reason,
      {
        paper_id: detail.paper_id,
        status: detail.status,
        current: detail.current,
        conflicts: [detail],
        accepted: acceptedResults.filter((r) => r.status === "accepted").length,
        results: acceptedResults,
      }
    ),
  };
}

async function handleSyncPush(
  request: Request,
  env: SyncWorkerEnv
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  const parsed = await parseJsonBody(request);
  if (!parsed.ok) {
    return errorResponse(request, env, 400, "INVALID_JSON", parsed.error);
  }

  const envelopeCheck = parsePushEnvelopes(parsed.value);
  if (!envelopeCheck.ok) {
    return errorResponse(request, env, 422, "INVALID_ENVELOPE", envelopeCheck.error);
  }

  const envelopes = envelopeCheck.envelopes;
  const conflicts: SyncConflictDetail[] = [];
  const plan: Array<{
    envelope: SyncEnvelope;
    action: "create" | "update" | "idempotent";
    previous?: PaperMetaRow;
  }> = [];

  // Track in-batch state so two envelopes for the same paper_id in one batch validate consistently.
  const virtualMeta = new Map<string, PaperMetaRow>();

  for (const envelope of envelopes) {
    let current = virtualMeta.get(envelope.paper_id);
    if (!current) {
      const row = await env.DB.prepare(
        "SELECT paper_id, revision, version_digest, updated_at, device_id, op, document_json, r2_key, last_seq FROM papers_meta WHERE paper_id = ?"
      )
        .bind(envelope.paper_id)
        .first<PaperMetaRow>();
      if (row) {
        current = row;
        virtualMeta.set(envelope.paper_id, row);
      }
    }

    if (!current) {
      plan.push({ envelope, action: "create" });
      virtualMeta.set(envelope.paper_id, {
        paper_id: envelope.paper_id,
        revision: envelope.revision,
        version_digest: envelope.version_digest,
        updated_at: envelope.updated_at,
        device_id: envelope.device_id,
        op: envelope.op,
        document_json:
          envelope.op === "upsert" && envelope.document !== undefined
            ? JSON.stringify(envelope.document)
            : null,
        r2_key: null,
        last_seq: 0,
      });
      continue;
    }

    const decision = checkServerConflict(current, envelope);
    if (decision.action === "conflict") {
      conflicts.push(decision.detail);
      continue;
    }
    if (decision.action === "idempotent") {
      plan.push({ envelope, action: "idempotent", previous: current });
      continue;
    }

    plan.push({ envelope, action: "update", previous: current });
    virtualMeta.set(envelope.paper_id, {
      paper_id: envelope.paper_id,
      revision: envelope.revision,
      version_digest: envelope.version_digest,
      updated_at: envelope.updated_at,
      device_id: envelope.device_id,
      op: envelope.op,
      document_json:
        envelope.op === "upsert" && envelope.document !== undefined
          ? JSON.stringify(envelope.document)
          : null,
      r2_key: null,
      last_seq: current.last_seq,
    });
  }

  if (conflicts.length > 0) {
    const first = conflicts[0];
    return errorResponse(
      request,
      env,
      409,
      "SYNC_CONFLICT",
      first.reason,
      {
        paper_id: first.paper_id,
        status: first.status,
        current: first.current,
        conflicts,
      }
    );
  }

  const tsIso = nowIso(env);
  const results: Array<{
    paper_id: string;
    revision: number;
    version_digest: string;
    op: SyncOp;
    status: "accepted" | "idempotent";
    seq: number;
  }> = [];

  for (const item of plan) {
    const { envelope, action, previous } = item;
    if (action === "idempotent") {
      results.push({
        paper_id: envelope.paper_id,
        revision: envelope.revision,
        version_digest: envelope.version_digest,
        op: envelope.op,
        status: "idempotent",
        seq: previous?.last_seq ?? 0,
      });
      continue;
    }

    const docJson =
      envelope.op === "upsert" && envelope.document !== undefined
        ? JSON.stringify(envelope.document)
        : null;

    // Optimistic lock CAS on papers_meta FIRST; only write sync_log after winning CAS.
    if (action === "create") {
      let inserted = false;
      try {
        const insertMeta = await env.DB.prepare(
          "INSERT INTO papers_meta (paper_id, revision, version_digest, updated_at, device_id, op, document_json, r2_key, last_seq) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0)"
        )
          .bind(
            envelope.paper_id,
            envelope.revision,
            envelope.version_digest,
            envelope.updated_at,
            envelope.device_id,
            envelope.op,
            docJson
          )
          .run();
        inserted = Number(insertMeta.meta?.changes ?? 0) === 1;
      } catch (err) {
        if (!isUniqueConstraintError(err)) {
          throw err;
        }
        inserted = false;
      }

      if (!inserted) {
        const resolved = await resolveCasConflictResponse(
          request,
          env,
          envelope,
          results
        );
        if (resolved.idempotent) {
          results.push({
            paper_id: envelope.paper_id,
            revision: envelope.revision,
            version_digest: envelope.version_digest,
            op: envelope.op,
            status: "idempotent",
            seq: resolved.seq,
          });
          continue;
        }
        return resolved.response;
      }
    } else if (previous) {
      const updateMeta = await env.DB.prepare(
        "UPDATE papers_meta SET revision = ?, version_digest = ?, updated_at = ?, device_id = ?, op = ?, document_json = ?, r2_key = NULL WHERE paper_id = ? AND revision = ? AND version_digest = ?"
      )
        .bind(
          envelope.revision,
          envelope.version_digest,
          envelope.updated_at,
          envelope.device_id,
          envelope.op,
          docJson,
          envelope.paper_id,
          previous.revision,
          previous.version_digest
        )
        .run();

      if (Number(updateMeta.meta?.changes ?? 0) !== 1) {
        const resolved = await resolveCasConflictResponse(
          request,
          env,
          envelope,
          results
        );
        if (resolved.idempotent) {
          results.push({
            paper_id: envelope.paper_id,
            revision: envelope.revision,
            version_digest: envelope.version_digest,
            op: envelope.op,
            status: "idempotent",
            seq: resolved.seq,
          });
          continue;
        }
        return resolved.response;
      }
    }

    const logInsert = await env.DB.prepare(
      "INSERT INTO sync_log (paper_id, revision, version_digest, updated_at, device_id, op, base_revision, base_digest, document_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
      .bind(
        envelope.paper_id,
        envelope.revision,
        envelope.version_digest,
        envelope.updated_at,
        envelope.device_id,
        envelope.op,
        envelope.base_revision ?? null,
        envelope.base_digest ?? null,
        docJson,
        tsIso
      )
      .run();

    const seq = Number(logInsert.meta?.last_row_id ?? 0);

    await env.DB.prepare(
      "UPDATE papers_meta SET last_seq = ? WHERE paper_id = ? AND revision = ? AND version_digest = ?"
    )
      .bind(seq, envelope.paper_id, envelope.revision, envelope.version_digest)
      .run();

    results.push({
      paper_id: envelope.paper_id,
      revision: envelope.revision,
      version_digest: envelope.version_digest,
      op: envelope.op,
      status: "accepted",
      seq,
    });
  }

  const nextCursor = await getLatestCursor(env);
  return jsonResponse(request, env, {
    ok: true,
    cursor: nextCursor,
    next_cursor: nextCursor,
    accepted: results.filter((r) => r.status === "accepted").length,
    idempotent: results.filter((r) => r.status === "idempotent").length,
    results,
  });
}

async function handleAssetPut(
  request: Request,
  env: SyncWorkerEnv,
  rawSha256: string
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  if (!SHA256_HEX_PATTERN.test(rawSha256)) {
    return errorResponse(
      request,
      env,
      400,
      "INVALID_SHA256",
      "Asset key must be a 64-character lowercase hex SHA-256 digest"
    );
  }

  const bytes = new Uint8Array(await request.arrayBuffer());
  const actual = await sha256Hex(bytes);
  if (!timingSafeEqualString(actual, rawSha256)) {
    return errorResponse(
      request,
      env,
      422,
      "DIGEST_MISMATCH",
      "Uploaded bytes SHA-256 digest does not match path parameter",
      { expected: rawSha256, actual }
    );
  }

  const contentType =
    request.headers.get("content-type")?.trim() || "application/octet-stream";

  await env.ASSETS.put(`assets/${rawSha256}`, bytes, {
    httpMetadata: { contentType },
  });

  return jsonResponse(request, env, {
    ok: true,
    sha256: rawSha256,
    size: bytes.byteLength,
    content_type: contentType,
  });
}

async function handleAssetGet(
  request: Request,
  env: SyncWorkerEnv,
  rawSha256: string
): Promise<Response> {
  const auth = await authenticateDevice(request, env);
  if (!auth.ok) {
    return errorResponse(request, env, auth.status, auth.code, auth.error);
  }

  if (!SHA256_HEX_PATTERN.test(rawSha256)) {
    return errorResponse(
      request,
      env,
      400,
      "INVALID_SHA256",
      "Asset key must be a 64-character lowercase hex SHA-256 digest"
    );
  }

  const obj = await env.ASSETS.get(`assets/${rawSha256}`);
  if (!obj) {
    return errorResponse(request, env, 404, "ASSET_NOT_FOUND", "Asset not found");
  }

  const body = await obj.arrayBuffer();
  const headers = buildCorsHeaders(request, env);
  headers.set(
    "Content-Type",
    obj.httpMetadata?.contentType || "application/octet-stream"
  );
  headers.set("Content-Length", String(body.byteLength));
  headers.set("ETag", `"${rawSha256}"`);
  headers.set("Cache-Control", "private, max-age=31536000, immutable");
  return new Response(body, { status: 200, headers });
}

/* -------------------------------------------------------------------------- */
/* Entry point                                                                */
/* -------------------------------------------------------------------------- */

export async function handleSyncRequest(
  request: Request,
  env: SyncWorkerEnv
): Promise<Response> {
  try {
    const method = request.method.toUpperCase();
    if (method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: buildCorsHeaders(request, env),
      });
    }

    const url = new URL(request.url);
    const pathname = url.pathname;

    if (method === "GET" && pathname === "/v1/health") {
      return jsonResponse(request, env, {
        ok: true,
        service: "tutoros-paper-sync",
        timestamp: nowIso(env),
      });
    }

    if (method === "POST" && pathname === "/v1/pair/create") {
      return await handlePairCreate(request, env);
    }

    if (method === "POST" && pathname === "/v1/pair/claim") {
      return await handlePairClaim(request, env);
    }

    if (method === "GET" && pathname === "/v1/devices") {
      return await handleDevicesList(request, env);
    }

    const revokeMatch = /^\/v1\/devices\/([^/]+)\/revoke$/.exec(pathname);
    if (method === "POST" && revokeMatch) {
      return await handleDeviceRevoke(request, env, revokeMatch[1]);
    }

    if (method === "GET" && pathname === "/v1/sync/pull") {
      return await handleSyncPull(request, env, url);
    }

    if (method === "POST" && pathname === "/v1/sync/push") {
      return await handleSyncPush(request, env);
    }

    const assetMatch = /^\/v1\/assets\/([^/]+)$/.exec(pathname);
    if (assetMatch) {
      if (method === "PUT") {
        return await handleAssetPut(request, env, assetMatch[1]);
      }
      if (method === "GET") {
        return await handleAssetGet(request, env, assetMatch[1]);
      }
    }

    return errorResponse(request, env, 404, "NOT_FOUND", `Route not found: ${method} ${pathname}`);
  } catch (err) {
    const message = err instanceof Error ? err.message : "Internal server error";
    return errorResponse(request, env, 500, "INTERNAL_ERROR", message);
  }
}

export default {
  fetch: handleSyncRequest,
};
