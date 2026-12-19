-- TutorOS Paper Sync Worker - Cloudflare D1 (SQLite) Schema
-- Offline-first multi-device sync storage.
-- Security: devices stores ONLY SHA-256 hashes of Bearer tokens (never plaintext).
-- pairing_codes stores ONLY SHA-256 hashes of normalized pairing codes.

CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY,
  name TEXT,
  token_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  last_seen_at TEXT,
  revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_devices_token_hash ON devices(token_hash);
CREATE INDEX IF NOT EXISTS idx_devices_revoked_at ON devices(revoked_at);

CREATE TABLE IF NOT EXISTS pairing_codes (
  code_hash TEXT PRIMARY KEY,
  created_by_device_id TEXT NOT NULL,
  endpoint_hint TEXT,
  issued_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  claimed_by_device_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_pairing_codes_expires_at ON pairing_codes(expires_at);

CREATE TABLE IF NOT EXISTS papers_meta (
  paper_id TEXT PRIMARY KEY,
  revision INTEGER NOT NULL,
  version_digest TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  device_id TEXT NOT NULL,
  op TEXT NOT NULL CHECK (op IN ('upsert', 'delete')),
  document_json TEXT,
  r2_key TEXT,
  last_seq INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_papers_meta_updated_at ON papers_meta(updated_at);
CREATE INDEX IF NOT EXISTS idx_papers_meta_last_seq ON papers_meta(last_seq);

CREATE TABLE IF NOT EXISTS sync_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  paper_id TEXT NOT NULL,
  revision INTEGER NOT NULL,
  version_digest TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  device_id TEXT NOT NULL,
  op TEXT NOT NULL CHECK (op IN ('upsert', 'delete')),
  base_revision INTEGER,
  base_digest TEXT,
  document_json TEXT,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sync_log_paper_id ON sync_log(paper_id);
CREATE INDEX IF NOT EXISTS idx_sync_log_created_at ON sync_log(created_at);
