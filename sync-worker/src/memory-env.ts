/**
 * Pure in-memory Cloudflare D1 + R2 adapter for offline testing and local dev.
 * Zero external runtime dependencies.
 */

import type {
  D1DatabaseLike,
  D1PreparedStatementLike,
  D1ResultLike,
  R2BucketLike,
  R2ObjectBodyLike,
  R2PutOptionsLike,
  SyncWorkerEnv,
} from "./index.ts";

interface StoredDevice {
  device_id: string;
  name: string | null;
  token_hash: string;
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
}

interface StoredPairingCode {
  code_hash: string;
  created_by_device_id: string;
  endpoint_hint: string | null;
  issued_at: string;
  expires_at: string;
  used_at: string | null;
  claimed_by_device_id: string | null;
}

interface StoredPaperMeta {
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: "upsert" | "delete";
  document_json: string | null;
  r2_key: string | null;
  last_seq: number;
}

interface StoredSyncLog {
  seq: number;
  paper_id: string;
  revision: number;
  version_digest: string;
  updated_at: string;
  device_id: string;
  op: "upsert" | "delete";
  base_revision: number | null;
  base_digest: string | null;
  document_json: string | null;
  created_at: string;
}

interface StoredR2Object {
  bytes: Uint8Array;
  contentType?: string;
  etag?: string;
}

function normalizeSql(sql: string): string {
  return sql.replace(/\s+/g, " ").trim().toLowerCase();
}

function cloneRow<T extends object>(row: T): Record<string, unknown> {
  return { ...row } as Record<string, unknown>;
}

class MemoryD1PreparedStatement implements D1PreparedStatementLike {
  private readonly db: MemoryD1Database;
  private readonly query: string;
  private readonly params: unknown[];

  constructor(db: MemoryD1Database, query: string, params: unknown[] = []) {
    this.db = db;
    this.query = query;
    this.params = params;
  }

  bind(...values: unknown[]): D1PreparedStatementLike {
    return new MemoryD1PreparedStatement(this.db, this.query, values);
  }

  async first<T = Record<string, unknown>>(): Promise<T | null> {
    const res = await this.all<T>();
    return res.results && res.results.length > 0 ? res.results[0] : null;
  }

  async all<T = Record<string, unknown>>(): Promise<D1ResultLike<T>> {
    return this.db.execute(this.query, this.params) as D1ResultLike<T>;
  }

  async run(): Promise<D1ResultLike> {
    return this.db.execute(this.query, this.params);
  }
}

export class MemoryD1Database implements D1DatabaseLike {
  readonly devices = new Map<string, StoredDevice>();
  readonly pairingCodes = new Map<string, StoredPairingCode>();
  readonly papersMeta = new Map<string, StoredPaperMeta>();
  readonly syncLog: StoredSyncLog[] = [];
  private nextSeq = 1;

  reset(): void {
    this.devices.clear();
    this.pairingCodes.clear();
    this.papersMeta.clear();
    this.syncLog.length = 0;
    this.nextSeq = 1;
  }

  prepare(query: string): D1PreparedStatementLike {
    return new MemoryD1PreparedStatement(this, query);
  }

  async batch<T = Record<string, unknown>>(
    statements: D1PreparedStatementLike[]
  ): Promise<D1ResultLike<T>[]> {
    const results: D1ResultLike<T>[] = [];
    for (const stmt of statements) {
      results.push(await stmt.all<T>());
    }
    return results;
  }

  execute(query: string, params: unknown[]): D1ResultLike {
    const norm = normalizeSql(query);

    // devices
    if (norm === "select count(*) as cnt from devices") {
      return {
        success: true,
        results: [{ cnt: this.devices.size }],
        meta: { changes: 0 },
      };
    }

    if (norm === "select count(*) as cnt from devices where revoked_at is null") {
      let cnt = 0;
      for (const dev of this.devices.values()) {
        if (dev.revoked_at === null) cnt += 1;
      }
      return { success: true, results: [{ cnt }], meta: { changes: 0 } };
    }

    if (
      norm ===
      "select device_id, name, token_hash, created_at, last_seen_at, revoked_at from devices where token_hash = ?"
    ) {
      const tokenHash = String(params[0]);
      for (const dev of this.devices.values()) {
        if (dev.token_hash === tokenHash) {
          return { success: true, results: [cloneRow(dev)], meta: { changes: 0 } };
        }
      }
      return { success: true, results: [], meta: { changes: 0 } };
    }

    if (norm === "select device_id from devices where device_id = ?") {
      const dev = this.devices.get(String(params[0]));
      return {
        success: true,
        results: dev ? [{ device_id: dev.device_id }] : [],
        meta: { changes: 0 },
      };
    }

    if (norm === "select device_id, revoked_at from devices where device_id = ?") {
      const dev = this.devices.get(String(params[0]));
      return {
        success: true,
        results: dev ? [{ device_id: dev.device_id, revoked_at: dev.revoked_at }] : [],
        meta: { changes: 0 },
      };
    }

    if (
      norm ===
      "select device_id, name, created_at, last_seen_at, revoked_at from devices order by created_at asc"
    ) {
      const rows = Array.from(this.devices.values())
        .sort((a, b) => a.created_at.localeCompare(b.created_at))
        .map((d) => ({
          device_id: d.device_id,
          name: d.name,
          created_at: d.created_at,
          last_seen_at: d.last_seen_at,
          revoked_at: d.revoked_at,
        }));
      return { success: true, results: rows, meta: { changes: 0 } };
    }

    if (
      norm ===
      "insert into devices (device_id, name, token_hash, created_at, last_seen_at, revoked_at) values (?, ?, ?, ?, ?, null)"
    ) {
      const deviceId = String(params[0]);
      const tokenHash = String(params[2]);
      if (this.devices.has(deviceId)) {
        throw new Error(`UNIQUE constraint failed: devices.device_id (${deviceId})`);
      }
      for (const dev of this.devices.values()) {
        if (dev.token_hash === tokenHash) {
          throw new Error("UNIQUE constraint failed: devices.token_hash");
        }
      }
      this.devices.set(deviceId, {
        device_id: deviceId,
        name: params[1] === null ? null : String(params[1]),
        token_hash: tokenHash,
        created_at: String(params[3]),
        last_seen_at: params[4] === null ? null : String(params[4]),
        revoked_at: null,
      });
      return { success: true, results: [], meta: { changes: 1 } };
    }

    if (norm === "update devices set last_seen_at = ? where device_id = ?") {
      const dev = this.devices.get(String(params[1]));
      if (!dev) return { success: true, results: [], meta: { changes: 0 } };
      dev.last_seen_at = params[0] === null ? null : String(params[0]);
      return { success: true, results: [], meta: { changes: 1 } };
    }

    if (norm === "update devices set revoked_at = ? where device_id = ?") {
      const dev = this.devices.get(String(params[1]));
      if (!dev) return { success: true, results: [], meta: { changes: 0 } };
      dev.revoked_at = params[0] === null ? null : String(params[0]);
      return { success: true, results: [], meta: { changes: 1 } };
    }

    // pairing_codes
    if (
      norm ===
      "insert into pairing_codes (code_hash, created_by_device_id, endpoint_hint, issued_at, expires_at, used_at, claimed_by_device_id) values (?, ?, ?, ?, ?, null, null)"
    ) {
      const codeHash = String(params[0]);
      if (this.pairingCodes.has(codeHash)) {
        throw new Error("UNIQUE constraint failed: pairing_codes.code_hash");
      }
      this.pairingCodes.set(codeHash, {
        code_hash: codeHash,
        created_by_device_id: String(params[1]),
        endpoint_hint: params[2] === null ? null : String(params[2]),
        issued_at: String(params[3]),
        expires_at: String(params[4]),
        used_at: null,
        claimed_by_device_id: null,
      });
      return { success: true, results: [], meta: { changes: 1 } };
    }

    if (
      norm ===
      "select code_hash, created_by_device_id, endpoint_hint, issued_at, expires_at, used_at, claimed_by_device_id from pairing_codes where code_hash = ?"
    ) {
      const row = this.pairingCodes.get(String(params[0]));
      return {
        success: true,
        results: row ? [cloneRow(row)] : [],
        meta: { changes: 0 },
      };
    }

    if (
      norm ===
      "update pairing_codes set used_at = ?, claimed_by_device_id = ? where code_hash = ? and used_at is null"
    ) {
      const row = this.pairingCodes.get(String(params[2]));
      if (!row || row.used_at !== null) {
        return { success: true, results: [], meta: { changes: 0 } };
      }
      row.used_at = String(params[0]);
      row.claimed_by_device_id = String(params[1]);
      return { success: true, results: [], meta: { changes: 1 } };
    }

    // papers_meta
    if (
      norm ===
      "select paper_id, revision, version_digest, updated_at, device_id, op, document_json, r2_key, last_seq from papers_meta where paper_id = ?"
    ) {
      const row = this.papersMeta.get(String(params[0]));
      return {
        success: true,
        results: row ? [cloneRow(row)] : [],
        meta: { changes: 0 },
      };
    }

    if (
      norm ===
      "insert into papers_meta (paper_id, revision, version_digest, updated_at, device_id, op, document_json, r2_key, last_seq) values (?, ?, ?, ?, ?, ?, ?, null, 0)"
    ) {
      const paperId = String(params[0]);
      if (this.papersMeta.has(paperId)) {
        throw new Error(`UNIQUE constraint failed: papers_meta.paper_id (${paperId})`);
      }
      this.papersMeta.set(paperId, {
        paper_id: paperId,
        revision: Number(params[1]),
        version_digest: String(params[2]),
        updated_at: String(params[3]),
        device_id: String(params[4]),
        op: params[5] as "upsert" | "delete",
        document_json: params[6] === null ? null : String(params[6]),
        r2_key: null,
        last_seq: 0,
      });
      return { success: true, results: [], meta: { changes: 1 } };
    }

    if (
      norm ===
      "update papers_meta set revision = ?, version_digest = ?, updated_at = ?, device_id = ?, op = ?, document_json = ?, r2_key = null where paper_id = ? and revision = ? and version_digest = ?"
    ) {
      const paperId = String(params[6]);
      const expectedRev = Number(params[7]);
      const expectedDigest = String(params[8]);
      const row = this.papersMeta.get(paperId);
      if (!row || row.revision !== expectedRev || row.version_digest !== expectedDigest) {
        return { success: true, results: [], meta: { changes: 0 } };
      }
      row.revision = Number(params[0]);
      row.version_digest = String(params[1]);
      row.updated_at = String(params[2]);
      row.device_id = String(params[3]);
      row.op = params[4] as "upsert" | "delete";
      row.document_json = params[5] === null ? null : String(params[5]);
      row.r2_key = null;
      return { success: true, results: [], meta: { changes: 1 } };
    }

    if (
      norm ===
      "update papers_meta set last_seq = ? where paper_id = ? and revision = ? and version_digest = ?"
    ) {
      const paperId = String(params[1]);
      const expectedRev = Number(params[2]);
      const expectedDigest = String(params[3]);
      const row = this.papersMeta.get(paperId);
      if (!row || row.revision !== expectedRev || row.version_digest !== expectedDigest) {
        return { success: true, results: [], meta: { changes: 0 } };
      }
      row.last_seq = Number(params[0]);
      return { success: true, results: [], meta: { changes: 1 } };
    }

    // sync_log
    if (
      norm ===
      "insert into sync_log (paper_id, revision, version_digest, updated_at, device_id, op, base_revision, base_digest, document_json, created_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    ) {
      const seq = this.nextSeq;
      this.nextSeq += 1;
      this.syncLog.push({
        seq,
        paper_id: String(params[0]),
        revision: Number(params[1]),
        version_digest: String(params[2]),
        updated_at: String(params[3]),
        device_id: String(params[4]),
        op: params[5] as "upsert" | "delete",
        base_revision: params[6] === null ? null : Number(params[6]),
        base_digest: params[7] === null ? null : String(params[7]),
        document_json: params[8] === null ? null : String(params[8]),
        created_at: String(params[9]),
      });
      return { success: true, results: [], meta: { changes: 1, last_row_id: seq } };
    }

    if (
      norm ===
      "select seq, paper_id, revision, version_digest, updated_at, device_id, op, base_revision, base_digest, document_json, created_at from sync_log where seq > ? order by seq asc limit ?"
    ) {
      const cursor = Number(params[0]);
      const limit = Number(params[1]);
      const rows = this.syncLog
        .filter((entry) => entry.seq > cursor)
        .slice(0, limit)
        .map((entry) => cloneRow(entry));
      return { success: true, results: rows, meta: { changes: 0 } };
    }

    if (norm === "select max(seq) as max_seq from sync_log") {
      const maxSeq =
        this.syncLog.length > 0 ? this.syncLog[this.syncLog.length - 1].seq : null;
      return { success: true, results: [{ max_seq: maxSeq }], meta: { changes: 0 } };
    }

    throw new Error(`Unsupported SQL in MemoryD1Database: ${query}`);
  }
}

export class MemoryR2Bucket implements R2BucketLike {
  readonly objects = new Map<string, StoredR2Object>();

  reset(): void {
    this.objects.clear();
  }

  async get(key: string): Promise<R2ObjectBodyLike | null> {
    const obj = this.objects.get(key);
    if (!obj) return null;
    const copy = new Uint8Array(obj.bytes.byteLength);
    copy.set(obj.bytes);
    return {
      async arrayBuffer() {
        return copy.buffer;
      },
      httpMetadata: obj.contentType ? { contentType: obj.contentType } : undefined,
      etag: obj.etag,
      size: obj.bytes.byteLength,
    };
  }

  async put(
    key: string,
    value: ArrayBuffer | Uint8Array,
    options?: R2PutOptionsLike
  ): Promise<void> {
    const src = value instanceof Uint8Array ? value : new Uint8Array(value);
    const copy = new Uint8Array(src.byteLength);
    copy.set(src);
    this.objects.set(key, {
      bytes: copy,
      contentType: options?.httpMetadata?.contentType,
      etag: key.split("/").pop(),
    });
  }

  async delete(key: string): Promise<void> {
    this.objects.delete(key);
  }
}

export interface MemorySyncEnvHandle {
  env: SyncWorkerEnv;
  db: MemoryD1Database;
  assets: MemoryR2Bucket;
  reset(): void;
  getStats(): {
    devices: number;
    pairingCodes: number;
    papers: number;
    syncLogEntries: number;
    assets: number;
  };
}

export function createMemorySyncEnv(
  overrides?: Partial<Omit<SyncWorkerEnv, "DB" | "ASSETS">>
): MemorySyncEnvHandle {
  const db = new MemoryD1Database();
  const assets = new MemoryR2Bucket();
  const env: SyncWorkerEnv = {
    DB: db,
    ASSETS: assets,
    ...overrides,
  };

  return {
    env,
    db,
    assets,
    reset() {
      db.reset();
      assets.reset();
    },
    getStats() {
      return {
        devices: db.devices.size,
        pairingCodes: db.pairingCodes.size,
        papers: db.papersMeta.size,
        syncLogEntries: db.syncLog.length,
        assets: assets.objects.size,
      };
    },
  };
}
