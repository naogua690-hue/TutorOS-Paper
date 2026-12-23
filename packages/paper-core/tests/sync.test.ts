import test from "node:test";
import assert from "node:assert/strict";

import {
  ackOutboxItem,
  addQuestion,
  addSection,
  collectReferencedAssetIds,
  computeSyncDigest,
  createEmptyDraft,
  createOfflineOutbox,
  createSyncDelta,
  createSyncEnvelope,
  detectSyncConflict,
  enqueueOutboxChange,
  generateDeviceId,
  generatePairingPayload,
  isPairingPayloadExpired,
  isValidSyncId,
  listReadyOutboxItems,
  markOutboxAttemptFailed,
  resolveConflictKeepBoth,
  SYNC_ID_PATTERN,
  updateQuestion,
  validatePairingPayload,
  validateSyncDelta,
  validateSyncEnvelope,
} from "../src/index.ts";

test("PairingPayload generation, validation, and exact expiry boundary", () => {
  const baseTime = Date.parse("2026-12-19T12:00:00.000Z");
  const payload = generatePairingPayload({
    device_id: "dev_laptop_01",
    endpoint_hint: "https://sync.local:8765",
    ttl_ms: 60_000,
    now: baseTime,
  });

  assert.equal(payload.device_id, "dev_laptop_01");
  assert.equal(payload.endpoint_hint, "https://sync.local:8765");
  assert.equal(payload.issued_at, "2026-12-19T12:00:00.000Z");
  assert.equal(payload.expires_at, "2026-12-19T12:01:00.000Z");

  const valid = validatePairingPayload(payload);
  assert.equal(valid.ok, true);

  // Exact expiry boundary: now >= expires_at => expired
  assert.equal(isPairingPayloadExpired(payload, baseTime + 59_999), false);
  assert.equal(isPairingPayloadExpired(payload, baseTime + 60_000), true);
  assert.equal(isPairingPayloadExpired(payload, baseTime + 60_001), true);
  assert.equal(isPairingPayloadExpired(payload, "not-a-date"), true);

  // Invalid inputs rejected
  assert.equal(validatePairingPayload(null).ok, false);
  assert.equal(validatePairingPayload({ ...payload, pairing_code: "bad code!" }).ok, false);
  assert.equal(validatePairingPayload({ ...payload, device_id: "bad/id" }).ok, false);
  assert.equal(validatePairingPayload({ ...payload, endpoint_hint: "has space" }).ok, false);
  assert.equal(
    validatePairingPayload({ ...payload, expires_at: payload.issued_at }).ok,
    false
  );
  assert.equal(
    validatePairingPayload({
      ...payload,
      expires_at: "2026-12-19T11:59:00.000Z",
    }).ok,
    false
  );
  assert.throws(() =>
    generatePairingPayload({ device_id: "dev_1", ttl_ms: 0, now: baseTime })
  );
});

test("SyncEnvelope and SyncDelta construction and validation", () => {
  const doc = createEmptyDraft("math", "同步测试卷");
  const digest = computeSyncDigest(JSON.stringify(doc));

  const upsertEnv = createSyncEnvelope({
    paper_id: "paper_01",
    revision: 2,
    version_digest: digest,
    updated_at: "2026-12-19T12:05:00.000Z",
    device_id: "dev_tablet_01",
    op: "upsert",
    base_revision: 1,
    base_digest: "aaaa1111bbbb2222",
    document: doc,
  });

  const deleteEnv = createSyncEnvelope({
    paper_id: "paper_02",
    revision: 3,
    version_digest: "deadbeef00001111",
    updated_at: "2026-12-19T12:06:00.000Z",
    device_id: "dev_tablet_01",
    op: "delete",
  });

  assert.equal(validateSyncEnvelope(upsertEnv).ok, true);
  assert.equal(validateSyncEnvelope(deleteEnv).ok, true);

  // Invalid envelopes
  assert.equal(validateSyncEnvelope({ ...upsertEnv, paper_id: "" }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, paper_id: "a".repeat(65) }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, revision: 0 }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, revision: 1.5 }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, version_digest: "x" }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, updated_at: "invalid" }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, device_id: "bad device" }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, op: "patch" }).ok, false);
  assert.equal(validateSyncEnvelope({ ...upsertEnv, base_revision: -1 }).ok, false);
  assert.equal(
    validateSyncEnvelope({ ...upsertEnv, document: { schema_version: "2.0" } }).ok,
    false
  );

  // Delta
  const delta = createSyncDelta({
    device_id: "dev_tablet_01",
    created_at: "2026-12-19T12:07:00.000Z",
    cursor: "cur_10",
    envelopes: [upsertEnv, deleteEnv],
  });
  assert.equal(validateSyncDelta(delta).ok, true);
  assert.equal(validateSyncDelta({ ...delta, envelopes: "nope" }).ok, false);

  const badDelta = validateSyncDelta({
    ...delta,
    envelopes: [upsertEnv, { ...deleteEnv, op: "invalid" }],
  });
  assert.equal(badDelta.ok, false);
  assert.match(badDelta.error, /index 1/);
});

test("detectSyncConflict distinguishes in_sync, fast-forward, and real conflicts", () => {
  // Identical
  assert.equal(
    detectSyncConflict(
      { revision: 2, version_digest: "dig_a" },
      { revision: 2, version_digest: "dig_a" }
    ).hasConflict,
    false
  );
  assert.equal(
    detectSyncConflict(
      { revision: 2, version_digest: "dig_a" },
      { revision: 2, version_digest: "dig_a" }
    ).status,
    "in_sync"
  );

  // Same revision, different digest
  const sameRevConflict = detectSyncConflict(
    { revision: 2, version_digest: "dig_local" },
    { revision: 2, version_digest: "dig_remote" }
  );
  assert.equal(sameRevConflict.hasConflict, true);
  assert.equal(sameRevConflict.status, "conflict_same_revision");

  // Clean remote fast-forward
  const remoteFf = detectSyncConflict(
    { revision: 2, version_digest: "dig_2" },
    { revision: 3, version_digest: "dig_3", base_revision: 2, base_digest: "dig_2" }
  );
  assert.equal(remoteFf.hasConflict, false);
  assert.equal(remoteFf.status, "remote_ahead");

  // Clean local fast-forward
  const localFf = detectSyncConflict(
    { revision: 3, version_digest: "dig_3", base_revision: 2, base_digest: "dig_2" },
    { revision: 2, version_digest: "dig_2" }
  );
  assert.equal(localFf.hasConflict, false);
  assert.equal(localFf.status, "local_ahead");

  // Diverged: remote forked from older base than local
  const remoteFork = detectSyncConflict(
    { revision: 2, version_digest: "dig_2_local", base_revision: 1, base_digest: "dig_1" },
    { revision: 3, version_digest: "dig_3_remote", base_revision: 1, base_digest: "dig_1" }
  );
  assert.equal(remoteFork.hasConflict, true);
  assert.equal(remoteFork.status, "conflict_diverged");

  // Diverged: local forked from older base than remote
  const localFork = detectSyncConflict(
    { revision: 4, version_digest: "dig_4_local", base_revision: 1, base_digest: "dig_1" },
    { revision: 2, version_digest: "dig_2_remote", base_revision: 1, base_digest: "dig_1" }
  );
  assert.equal(localFork.hasConflict, true);
  assert.equal(localFork.status, "conflict_diverged");

  // Diverged: base_digest mismatch on expected revision
  const digestMismatch = detectSyncConflict(
    { revision: 2, version_digest: "dig_2_a" },
    { revision: 3, version_digest: "dig_3", base_revision: 2, base_digest: "dig_2_b" }
  );
  assert.equal(digestMismatch.hasConflict, true);
  assert.equal(digestMismatch.status, "conflict_diverged");
});

test("resolveConflictKeepBoth preserves both docs, media refs, and enforces valid id length", () => {
  const longId = "p".repeat(64);
  let remoteDoc = createEmptyDraft("math", "期末测试卷");
  remoteDoc.meta.id = longId;
  remoteDoc = addSection(remoteDoc, { title: "选择题", section_type: "choice", score_each: 5 });
  const rSec = remoteDoc.sections[0];
  const rGrp = rSec.groups[0];
  const rQ = rGrp.questions[0];
  remoteDoc = updateQuestion(remoteDoc, rSec.id, rGrp.id, rQ.id, {
    stem: "远端题目",
    answers: ["A"],
    media: [{ type: "image", asset_id: "asset_remote_1", alt: "远端图" }],
  });

  let localDoc = JSON.parse(JSON.stringify(remoteDoc));
  localDoc = updateQuestion(localDoc, rSec.id, rGrp.id, rQ.id, {
    stem: "本地冲突修改题目",
    answers: ["B"],
    media: [{ type: "image", asset_id: "asset_local_1", alt: "本地图" }],
  });
  localDoc = addQuestion(localDoc, rSec.id, rGrp.id, {
    stem: "本地新增题目",
    answers: ["C"],
  });

  const resolved = resolveConflictKeepBoth(localDoc, remoteDoc, {
    now: "2026-12-19T12:30:00.000Z",
  });

  // Valid new ID <= 64 chars and distinct from remote
  assert.match(resolved.localCopyId, SYNC_ID_PATTERN);
  assert.ok(resolved.localCopyId.length <= 64);
  assert.notEqual(resolved.localCopyId, remoteDoc.meta.id);
  assert.equal(resolved.localCopy.meta.id, resolved.localCopyId);
  assert.equal(resolved.canonicalRemote.meta.id, longId);

  // Title suffix applied cleanly
  assert.equal(resolved.canonicalRemote.meta.title, "期末测试卷");
  assert.equal(resolved.localCopy.meta.title, "期末测试卷（冲突副本）");

  // Re-applying suffix doesn't duplicate it
  const resolvedAgain = resolveConflictKeepBoth(resolved.localCopy, remoteDoc);
  assert.equal(resolvedAgain.localCopy.meta.title, "期末测试卷（冲突副本）");

  // Zero data loss: both questions and media references preserved
  assert.deepEqual(collectReferencedAssetIds(resolved.canonicalRemote), ["asset_remote_1"]);
  assert.deepEqual(collectReferencedAssetIds(resolved.localCopy), ["asset_local_1"]);
  assert.equal(resolved.canonicalRemote.sections[0].groups[0].questions.length, 1);
  assert.equal(resolved.localCopy.sections[0].groups[0].questions.length, 2);

  // Custom invalid copyId rejected
  assert.throws(() =>
    resolveConflictKeepBoth(localDoc, remoteDoc, { copyId: "invalid id!" })
  );
  assert.throws(() =>
    resolveConflictKeepBoth(localDoc, remoteDoc, { copyId: longId })
  );
});

test("OfflineOutbox coalesces edits, converges delete, backs off failures, and guards stale ack", () => {
  let state = createOfflineOutbox();
  const t0 = "2026-12-19T12:00:00.000Z";
  const t1 = "2026-12-19T12:01:00.000Z";
  const t2 = "2026-12-19T12:02:00.000Z";

  // 1. Enqueue paper_a rev 2 (base rev 1)
  state = enqueueOutboxChange(state, {
    paper_id: "paper_a",
    revision: 2,
    version_digest: "dig_a_2",
    updated_at: t0,
    device_id: "dev_1",
    op: "upsert",
    base_revision: 1,
    base_digest: "dig_a_1",
  });
  assert.equal(state.items.length, 1);

  // 2. Coalesce consecutive edit rev 3: keeps original base_revision/base_digest
  state = enqueueOutboxChange(state, {
    paper_id: "paper_a",
    revision: 3,
    version_digest: "dig_a_3",
    updated_at: t1,
    device_id: "dev_1",
    op: "upsert",
    base_revision: 2,
    base_digest: "dig_a_2",
  });
  assert.equal(state.items.length, 1);
  assert.equal(state.items[0].revision, 3);
  assert.equal(state.items[0].version_digest, "dig_a_3");
  assert.equal(state.items[0].base_revision, 1);
  assert.equal(state.items[0].base_digest, "dig_a_1");

  // 3. Stale lower revision enqueue is ignored
  state = enqueueOutboxChange(state, {
    paper_id: "paper_a",
    revision: 2,
    version_digest: "dig_a_stale",
    updated_at: t2,
    device_id: "dev_1",
    op: "upsert",
  });
  assert.equal(state.items[0].revision, 3);
  assert.equal(state.items[0].version_digest, "dig_a_3");

  // 4. upsert followed by delete converges to delete
  state = enqueueOutboxChange(state, {
    paper_id: "paper_b",
    revision: 1,
    version_digest: "dig_b_1",
    updated_at: t0,
    device_id: "dev_1",
    op: "upsert",
  });
  state = enqueueOutboxChange(state, {
    paper_id: "paper_b",
    revision: 2,
    version_digest: "dig_b_2",
    updated_at: t1,
    device_id: "dev_1",
    op: "delete",
  });
  const itemB = state.items.find((i) => i.paper_id === "paper_b");
  assert.equal(itemB?.op, "delete");
  assert.equal(itemB?.revision, 2);

  // 5. Failure backoff and ready filtering
  state = markOutboxAttemptFailed(state, "paper_a", "network timeout", {
    now: t2,
    baseBackoffMs: 2_000,
    maxBackoffMs: 10_000,
  });
  const failedA1 = state.items.find((i) => i.paper_id === "paper_a")!;
  assert.equal(failedA1.attempt_count, 1);
  assert.equal(failedA1.last_error, "network timeout");
  assert.equal(
    failedA1.next_retry_at,
    new Date(Date.parse(t2) + 2_000).toISOString()
  );

  // Immediately at t2, only paper_b is ready
  assert.deepEqual(
    listReadyOutboxItems(state, t2).map((i) => i.paper_id),
    ["paper_b"]
  );
  // After backoff expires, both are ready
  assert.deepEqual(
    listReadyOutboxItems(state, Date.parse(t2) + 2_000).map((i) => i.paper_id),
    ["paper_a", "paper_b"]
  );

  // Second failure doubles backoff
  state = markOutboxAttemptFailed(state, "paper_a", "503 unavailable", {
    now: Date.parse(t2) + 2_000,
    baseBackoffMs: 2_000,
    maxBackoffMs: 10_000,
  });
  const failedA2 = state.items.find((i) => i.paper_id === "paper_a")!;
  assert.equal(failedA2.attempt_count, 2);
  assert.equal(
    failedA2.next_retry_at,
    new Date(Date.parse(t2) + 6_000).toISOString()
  );

  // 6. Stale ack refuses to delete newer local change
  state = ackOutboxItem(state, "paper_a", 2);
  assert.equal(state.items.some((i) => i.paper_id === "paper_a"), true);

  // Exact or newer ack removes the item
  state = ackOutboxItem(state, "paper_a", 3);
  assert.equal(state.items.some((i) => i.paper_id === "paper_a"), false);
  state = ackOutboxItem(state, "paper_b", 5);
  assert.equal(state.items.length, 0);
});

test("generateDeviceId produces valid sync IDs", () => {
  const id1 = generateDeviceId("pad");
  const id2 = generateDeviceId("pad");
  assert.equal(isValidSyncId(id1), true);
  assert.equal(isValidSyncId(id2), true);
  assert.notEqual(id1, id2);
});
