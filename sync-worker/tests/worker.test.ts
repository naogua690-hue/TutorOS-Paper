import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

import worker, {
  handleSyncRequest,
  type D1DatabaseLike,
  type D1PreparedStatementLike,
  type SyncWorkerEnv,
} from "../src/index.ts";
import { createMemorySyncEnv } from "../src/memory-env.ts";
import { startLocalSyncServer } from "../src/local-server.ts";
import {
  addQuestion,
  addSection,
  collectReferencedAssetIds,
  computeSyncDigest,
  createEmptyDraft,
  createSyncDelta,
  createSyncEnvelope,
  resolveConflictKeepBoth,
  SYNC_ID_PATTERN,
  updateQuestion,
  validatePairingPayload,
  validateSyncDelta,
} from "../../packages/paper-core/src/index.ts";

const BASE_URL = "https://sync.local.test";

async function callJson(
  env: SyncWorkerEnv,
  method: string,
  path: string,
  options?: { token?: string; body?: unknown }
): Promise<{ status: number; body: Record<string, any>; headers: Headers }> {
  const headers = new Headers();
  if (options?.token) {
    headers.set("Authorization", `Bearer ${options.token}`);
  }
  let body: string | undefined;
  if (options?.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }
  const req = new Request(`${BASE_URL}${path}`, { method, headers, body });
  const res = await handleSyncRequest(req, env);
  const parsed = (await res.json()) as Record<string, any>;
  return { status: res.status, body: parsed, headers: res.headers };
}

function sha256(bytes: Uint8Array): string {
  return createHash("sha256").update(bytes).digest("hex");
}

function makeSamplePaper(id: string, title: string, stem: string, assetId?: string) {
  let doc = createEmptyDraft("math", title);
  doc.meta.id = id;
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 5 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  doc = updateQuestion(doc, sec.id, grp.id, q.id, {
    stem,
    answers: ["A"],
    media: assetId ? [{ type: "image", asset_id: assetId, alt: "插图" }] : [],
  });
  return doc;
}

test("1. Health check, CORS preflight, and unauthenticated 401 guards", async () => {
  const { env } = createMemorySyncEnv();

  // Health requires no auth
  const health = await worker.fetch(new Request(`${BASE_URL}/v1/health`), env);
  assert.equal(health.status, 200);
  const healthBody = (await health.json()) as Record<string, unknown>;
  assert.equal(healthBody.ok, true);
  assert.equal(health.headers.get("Access-Control-Allow-Origin"), "*");

  // CORS preflight
  const preflight = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/sync/push`, {
      method: "OPTIONS",
      headers: {
        Origin: "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
      },
    }),
    env
  );
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Origin"), "*");
  assert.match(preflight.headers.get("Access-Control-Allow-Headers") ?? "", /Authorization/);

  // Protected routes reject missing/invalid tokens with 401
  const fakeSha = "a".repeat(64);
  const protectedChecks: Array<[string, string, unknown?]> = [
    ["GET", "/v1/devices"],
    ["POST", "/v1/devices/dev_1/revoke"],
    ["GET", "/v1/sync/pull"],
    ["POST", "/v1/sync/push", {}],
    ["PUT", `/v1/assets/${fakeSha}`, { dummy: true }],
    ["GET", `/v1/assets/${fakeSha}`],
  ];

  for (const [method, path, body] of protectedChecks) {
    const res = await callJson(env, method, path, { body });
    assert.equal(res.status, 401, `${method} ${path} should return 401 without token`);

    const badTokenRes = await callJson(env, method, path, {
      token: "tp_invalid_token_value_1234567890",
      body,
    });
    assert.equal(badTokenRes.status, 401, `${method} ${path} should return 401 with bad token`);
  }

  // Unknown route returns 404
  const notFound = await callJson(env, "GET", "/v1/does-not-exist");
  assert.equal(notFound.status, 404);
});

test("2. Dual-device pairing: bootstrap, claim, expiry boundary, single-use, and DB stores hashes only", async () => {
  let clockMs = Date.parse("2026-12-19T12:00:00.000Z");
  const { env, db } = createMemorySyncEnv({ NOW: () => clockMs });

  // Bootstrap first device
  const createA = await callJson(env, "POST", "/v1/pair/create", {
    body: {
      device_id: "dev_laptop",
      device_name: "教师笔记本",
      endpoint_hint: "http://127.0.0.1:8787",
      ttl_ms: 60_000,
    },
  });
  assert.equal(createA.status, 200);
  assert.equal(createA.body.bootstrapped, true);
  assert.equal(createA.body.device_id, "dev_laptop");
  assert.equal(typeof createA.body.device_token, "string");
  assert.ok(validatePairingPayload(createA.body).ok);

  const tokenA = createA.body.device_token as string;
  const code1 = createA.body.pairing_code as string;

  // Verify DB stores SHA-256 hashes ONLY (never plaintext token or pairing code)
  const storedA = db.devices.get("dev_laptop");
  assert.ok(storedA);
  assert.notEqual(storedA.token_hash, tokenA);
  assert.match(storedA.token_hash, /^[0-9a-f]{64}$/);
  assert.equal(db.pairingCodes.has(code1), false);

  // Once an active device exists, pair/create requires Bearer auth
  const unauthCreate = await callJson(env, "POST", "/v1/pair/create", { body: {} });
  assert.equal(unauthCreate.status, 401);

  // Non-existent pairing code -> 404; invalid format -> 400
  const missingCode = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: "AAAA-BBBB" },
  });
  assert.equal(missingCode.status, 404);

  const badCode = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: "bad!" },
  });
  assert.equal(badCode.status, 400);

  // Claim with device B (case-insensitive / trimmed input)
  clockMs += 59_999; // still valid 1ms before expiry
  const claimB = await callJson(env, "POST", "/v1/pair/claim", {
    body: {
      pairing_code: `  ${code1.toLowerCase()}  `,
      device_id: "dev_tablet",
      device_name: "课堂平板",
    },
  });
  assert.equal(claimB.status, 200);
  assert.equal(claimB.body.device_id, "dev_tablet");
  assert.equal(claimB.body.paired_from_device_id, "dev_laptop");
  assert.equal(typeof claimB.body.device_token, "string");
  assert.notEqual(claimB.body.device_token, tokenA);

  // Reusing the same pairing code must be rejected with 410
  const reuseClaim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: code1, device_id: "dev_extra" },
  });
  assert.equal(reuseClaim.status, 410);
  assert.equal(reuseClaim.body.code, "PAIRING_USED");

  // Create a second code and let it expire at exact boundary (now === expires_at)
  const createExpired = await callJson(env, "POST", "/v1/pair/create", {
    token: tokenA,
    body: { ttl_ms: 10_000 },
  });
  assert.equal(createExpired.status, 200);
  assert.equal(createExpired.body.bootstrapped, false);
  assert.equal(createExpired.body.device_token, undefined);
  const codeExpired = createExpired.body.pairing_code as string;

  clockMs += 10_000;
  const expiredClaim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: codeExpired, device_id: "dev_late" },
  });
  assert.equal(expiredClaim.status, 410);
  assert.equal(expiredClaim.body.code, "PAIRING_EXPIRED");

  // Device listing omits tokens and hashes
  const listRes = await callJson(env, "GET", "/v1/devices", { token: tokenA });
  assert.equal(listRes.status, 200);
  assert.equal(listRes.body.devices.length, 2);
  for (const d of listRes.body.devices) {
    assert.equal("token_hash" in d, false);
    assert.equal("device_token" in d, false);
    assert.equal(d.active, true);
  }
});

test("3. Push (create, fast-forward, idempotent retry, delete tombstone) -> incremental pull with cursor", async () => {
  const { env, db } = createMemorySyncEnv();

  const boot = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_a" },
  });
  const tokenA = boot.body.device_token as string;
  const claim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: boot.body.pairing_code, device_id: "dev_b" },
  });
  const tokenB = claim.body.device_token as string;

  // Invalid envelope -> 422
  const badPush = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenA,
    body: { paper_id: "invalid id!", revision: 0 },
  });
  assert.equal(badPush.status, 422);

  // Invalid pull cursor -> 400
  const badCursor = await callJson(env, "GET", "/v1/sync/pull?cursor=-1", {
    token: tokenB,
  });
  assert.equal(badCursor.status, 400);
  const badCursorAlpha = await callJson(env, "GET", "/v1/sync/pull?cursor=abc", {
    token: tokenB,
  });
  assert.equal(badCursorAlpha.status, 400);

  // Push paper_1 rev 1
  const docV1 = makeSamplePaper("paper_1", "期中数学卷", "题目 v1");
  const digV1 = computeSyncDigest(JSON.stringify(docV1));
  const envV1 = createSyncEnvelope({
    paper_id: "paper_1",
    revision: 1,
    version_digest: digV1,
    device_id: "dev_a",
    op: "upsert",
    document: docV1,
  });

  const push1 = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenA,
    body: envV1,
  });
  assert.equal(push1.status, 200);
  assert.equal(push1.body.accepted, 1);
  assert.equal(push1.body.idempotent, 0);
  assert.equal(push1.body.next_cursor, "1");

  // Idempotent retry of exact same revision + digest -> 200, no duplicate log entry
  const push1Retry = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenA,
    body: envV1,
  });
  assert.equal(push1Retry.status, 200);
  assert.equal(push1Retry.body.accepted, 0);
  assert.equal(push1Retry.body.idempotent, 1);
  assert.equal(db.syncLog.length, 1);

  // Device B pulls from cursor=0
  const pull1 = await callJson(env, "GET", "/v1/sync/pull?cursor=0", {
    token: tokenB,
  });
  assert.equal(pull1.status, 200);
  assert.ok(validateSyncDelta(pull1.body).ok);
  assert.equal(pull1.body.envelopes.length, 1);
  assert.equal(pull1.body.envelopes[0].paper_id, "paper_1");
  assert.equal(pull1.body.envelopes[0].document.meta.title, "期中数学卷");
  assert.equal(pull1.body.next_cursor, "1");
  assert.equal(pull1.body.has_more, false);

  // Device A pushes fast-forward rev 2 + paper_2 rev 1 via SyncDelta batch
  const docV2 = makeSamplePaper("paper_1", "期中数学卷（修订）", "题目 v2");
  const digV2 = computeSyncDigest(JSON.stringify(docV2));
  const doc2 = makeSamplePaper("paper_2", "单元测试卷", "临时试卷");
  const dig2 = computeSyncDigest(JSON.stringify(doc2));

  const deltaBatch = createSyncDelta({
    device_id: "dev_a",
    envelopes: [
      createSyncEnvelope({
        paper_id: "paper_1",
        revision: 2,
        version_digest: digV2,
        base_revision: 1,
        base_digest: digV1,
        device_id: "dev_a",
        op: "upsert",
        document: docV2,
      }),
      createSyncEnvelope({
        paper_id: "paper_2",
        revision: 1,
        version_digest: dig2,
        device_id: "dev_a",
        op: "upsert",
        document: doc2,
      }),
    ],
  });

  const pushBatch = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenA,
    body: deltaBatch,
  });
  assert.equal(pushBatch.status, 200);
  assert.equal(pushBatch.body.accepted, 2);
  assert.equal(pushBatch.body.next_cursor, "3");

  // Delete tombstone for paper_2
  const deleteEnv = createSyncEnvelope({
    paper_id: "paper_2",
    revision: 2,
    version_digest: "deadbeef00001111",
    base_revision: 1,
    base_digest: dig2,
    device_id: "dev_a",
    op: "delete",
  });
  const pushDel = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenA,
    body: deleteEnv,
  });
  assert.equal(pushDel.status, 200);
  assert.equal(pushDel.body.next_cursor, "4");

  // Incremental pull with limit=2 tests cursor advancement & has_more
  const pullPage1 = await callJson(env, "GET", "/v1/sync/pull?cursor=1&limit=2", {
    token: tokenB,
  });
  assert.equal(pullPage1.status, 200);
  assert.equal(pullPage1.body.envelopes.length, 2);
  assert.equal(pullPage1.body.next_cursor, "3");
  assert.equal(pullPage1.body.has_more, true);

  const pullPage2 = await callJson(
    env,
    "GET",
    `/v1/sync/pull?cursor=${pullPage1.body.next_cursor}&limit=2`,
    { token: tokenB }
  );
  assert.equal(pullPage2.status, 200);
  assert.equal(pullPage2.body.envelopes.length, 1);
  assert.equal(pullPage2.body.envelopes[0].paper_id, "paper_2");
  assert.equal(pullPage2.body.envelopes[0].op, "delete");
  assert.equal(pullPage2.body.envelopes[0].document, undefined);
  assert.equal(pullPage2.body.next_cursor, "4");
  assert.equal(pullPage2.body.has_more, false);

  // Pulling at latest cursor returns empty delta
  const pullEmpty = await callJson(env, "GET", "/v1/sync/pull?cursor=4", {
    token: tokenB,
  });
  assert.equal(pullEmpty.status, 200);
  assert.equal(pullEmpty.body.envelopes.length, 0);
  assert.equal(pullEmpty.body.next_cursor, "4");
});

test("4. Concurrent conflict returns 409 with server snapshot and integrates with resolveConflictKeepBoth", async () => {
  const { env } = createMemorySyncEnv();

  const boot = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_a" },
  });
  const tokenA = boot.body.device_token as string;
  const claim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: boot.body.pairing_code, device_id: "dev_b" },
  });
  const tokenB = claim.body.device_token as string;

  const baseDoc = makeSamplePaper("paper_conflict", "期末模拟卷", "原始题目", "asset_base");
  const baseDigest = computeSyncDigest(JSON.stringify(baseDoc));
  assert.equal(
    (
      await callJson(env, "POST", "/v1/sync/push", {
        token: tokenA,
        body: createSyncEnvelope({
          paper_id: "paper_conflict",
          revision: 1,
          version_digest: baseDigest,
          device_id: "dev_a",
          op: "upsert",
          document: baseDoc,
        }),
      })
    ).status,
    200
  );

  // Device A fast-forwards to revision 2
  const remoteDoc = makeSamplePaper("paper_conflict", "期末模拟卷", "设备 A 修改题目", "asset_remote");
  const remoteDigest = computeSyncDigest(JSON.stringify(remoteDoc));
  assert.equal(
    (
      await callJson(env, "POST", "/v1/sync/push", {
        token: tokenA,
        body: createSyncEnvelope({
          paper_id: "paper_conflict",
          revision: 2,
          version_digest: remoteDigest,
          base_revision: 1,
          base_digest: baseDigest,
          device_id: "dev_a",
          op: "upsert",
          document: remoteDoc,
        }),
      })
    ).status,
    200
  );

  // Device B offline edit: same revision (2), different digest -> 409
  let localDoc = makeSamplePaper("paper_conflict", "期末模拟卷", "设备 B 冲突修改", "asset_local");
  const sec = localDoc.sections[0];
  localDoc = addQuestion(localDoc, sec.id, sec.groups[0].id, {
    stem: "设备 B 新增题",
    answers: ["C"],
  });
  const localDigest = computeSyncDigest(JSON.stringify(localDoc));

  const sameRevConflict = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenB,
    body: createSyncEnvelope({
      paper_id: "paper_conflict",
      revision: 2,
      version_digest: localDigest,
      base_revision: 1,
      base_digest: baseDigest,
      device_id: "dev_b",
      op: "upsert",
      document: localDoc,
    }),
  });
  assert.equal(sameRevConflict.status, 409);
  assert.equal(sameRevConflict.body.code, "SYNC_CONFLICT");
  assert.equal(sameRevConflict.body.status, "conflict_same_revision");
  assert.equal(sameRevConflict.body.current.revision, 2);
  assert.equal(sameRevConflict.body.current.version_digest, remoteDigest);
  assert.equal(
    sameRevConflict.body.current.document.sections[0].groups[0].questions[0].stem,
    "设备 A 修改题目"
  );

  // Stale lower revision (1 < 2) -> 409
  const staleConflict = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenB,
    body: createSyncEnvelope({
      paper_id: "paper_conflict",
      revision: 1,
      version_digest: "1111222233334444",
      device_id: "dev_b",
      op: "upsert",
      document: localDoc,
    }),
  });
  assert.equal(staleConflict.status, 409);
  assert.equal(staleConflict.body.status, "conflict_stale_revision");

  // Higher revision (3) forked from older base_revision (1 < 2) -> 409
  const divergedConflict = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenB,
    body: createSyncEnvelope({
      paper_id: "paper_conflict",
      revision: 3,
      version_digest: localDigest,
      base_revision: 1,
      base_digest: baseDigest,
      device_id: "dev_b",
      op: "upsert",
      document: localDoc,
    }),
  });
  assert.equal(divergedConflict.status, 409);
  assert.equal(divergedConflict.body.status, "conflict_diverged");

  // Resolve conflict using paper-core's resolveConflictKeepBoth with server snapshot
  const resolved = resolveConflictKeepBoth(
    localDoc,
    sameRevConflict.body.current.document
  );
  assert.match(resolved.localCopyId, SYNC_ID_PATTERN);
  assert.notEqual(resolved.localCopyId, "paper_conflict");
  assert.equal(resolved.localCopy.meta.title, "期末模拟卷（冲突副本）");
  assert.deepEqual(collectReferencedAssetIds(resolved.canonicalRemote), ["asset_remote"]);
  assert.deepEqual(collectReferencedAssetIds(resolved.localCopy), ["asset_local"]);
  assert.equal(resolved.localCopy.sections[0].groups[0].questions.length, 2);

  // Push the preserved local copy under its new ID -> 200
  const copyPush = await callJson(env, "POST", "/v1/sync/push", {
    token: tokenB,
    body: createSyncEnvelope({
      paper_id: resolved.localCopyId,
      revision: 1,
      version_digest: computeSyncDigest(JSON.stringify(resolved.localCopy)),
      device_id: "dev_b",
      op: "upsert",
      document: resolved.localCopy,
    }),
  });
  assert.equal(copyPush.status, 200);
  assert.equal(copyPush.body.accepted, 1);
});

test("5. Revoking a device immediately rejects its token with 401 on all protected endpoints", async () => {
  const { env } = createMemorySyncEnv();

  const boot = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_admin" },
  });
  const tokenAdmin = boot.body.device_token as string;
  const claim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: boot.body.pairing_code, device_id: "dev_lost" },
  });
  const tokenLost = claim.body.device_token as string;

  // Upload an asset while dev_lost is still active
  const bytes = new Uint8Array([1, 2, 3, 4, 5]);
  const digest = sha256(bytes);
  const putBefore = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/assets/${digest}`, {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${tokenLost}`,
        "Content-Type": "application/octet-stream",
      },
      body: bytes,
    }),
    env
  );
  assert.equal(putBefore.status, 200);

  // Admin revokes dev_lost
  const revokeRes = await callJson(env, "POST", "/v1/devices/dev_lost/revoke", {
    token: tokenAdmin,
  });
  assert.equal(revokeRes.status, 200);
  assert.equal(revokeRes.body.revoked, true);
  assert.equal(revokeRes.body.device_id, "dev_lost");

  // Unknown device revoke -> 404
  const revokeMissing = await callJson(env, "POST", "/v1/devices/no_such_dev/revoke", {
    token: tokenAdmin,
  });
  assert.equal(revokeMissing.status, 404);

  // Every protected endpoint must immediately return 401 for dev_lost
  const revokedChecks: Array<[string, string, unknown?]> = [
    ["GET", "/v1/devices"],
    ["POST", "/v1/devices/dev_admin/revoke"],
    ["POST", "/v1/pair/create", {}],
    ["GET", "/v1/sync/pull"],
    ["POST", "/v1/sync/push", {}],
    ["PUT", `/v1/assets/${digest}`, {}],
    ["GET", `/v1/assets/${digest}`],
  ];
  for (const [method, path, body] of revokedChecks) {
    const res = await callJson(env, method, path, { token: tokenLost, body });
    assert.equal(res.status, 401, `Revoked token must get 401 on ${method} ${path}`);
    assert.equal(res.body.code, "DEVICE_REVOKED");
  }

  // Admin device remains unaffected
  const adminDevices = await callJson(env, "GET", "/v1/devices", {
    token: tokenAdmin,
  });
  assert.equal(adminDevices.status, 200);
  const lostEntry = adminDevices.body.devices.find(
    (d: Record<string, unknown>) => d.device_id === "dev_lost"
  );
  assert.equal(lostEntry.active, false);
  assert.ok(lostEntry.revoked_at);
});

test("6. Assets PUT/GET binary roundtrip, SHA-256 verification, invalid keys, and 404", async () => {
  const { env } = createMemorySyncEnv();

  const boot = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_media" },
  });
  const token = boot.body.device_token as string;

  // Binary PNG-like payload with non-ASCII bytes
  const payload = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0xff, 0x00, 0xab]);
  const digest = sha256(payload);

  // Invalid sha256 keys -> 400
  for (const badKey of ["short", digest.toUpperCase(), "g".repeat(64)]) {
    const badRes = await handleSyncRequest(
      new Request(`${BASE_URL}/v1/assets/${badKey}`, {
        method: "PUT",
        headers: { Authorization: `Bearer ${token}` },
        body: payload,
      }),
      env
    );
    assert.equal(badRes.status, 400, `Expected 400 for key ${badKey}`);
  }

  // Mismatched SHA-256 -> 422
  const wrongDigest = "0".repeat(64);
  const mismatch = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/assets/${wrongDigest}`, {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "image/png",
      },
      body: payload,
    }),
    env
  );
  assert.equal(mismatch.status, 422);
  const mismatchBody = (await mismatch.json()) as Record<string, unknown>;
  assert.equal(mismatchBody.code, "DIGEST_MISMATCH");

  // Missing asset -> 404
  const missing = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/assets/${digest}`, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
    }),
    env
  );
  assert.equal(missing.status, 404);

  // Valid PUT -> 200
  const putRes = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/assets/${digest}`, {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "image/png",
      },
      body: payload,
    }),
    env
  );
  assert.equal(putRes.status, 200);
  const putBody = (await putRes.json()) as Record<string, unknown>;
  assert.equal(putBody.sha256, digest);
  assert.equal(putBody.size, payload.byteLength);

  // Valid GET -> exact binary roundtrip & Content-Type
  const getRes = await handleSyncRequest(
    new Request(`${BASE_URL}/v1/assets/${digest}`, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
    }),
    env
  );
  assert.equal(getRes.status, 200);
  assert.equal(getRes.headers.get("Content-Type"), "image/png");
  assert.equal(getRes.headers.get("ETag"), `"${digest}"`);
  const gotBytes = new Uint8Array(await getRes.arrayBuffer());
  assert.deepEqual(gotBytes, payload);
});

test("7. Local Node HTTP server wrapper binds to 127.0.0.1 and serves requests", async () => {
  const server = await startLocalSyncServer({ port: 0 });
  try {
    assert.equal(server.host, "127.0.0.1");
    const healthRes = await fetch(`${server.url}/v1/health`);
    assert.equal(healthRes.status, 200);

    const createRes = await fetch(`${server.url}/v1/pair/create`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ device_id: "dev_http_1" }),
    });
    assert.equal(createRes.status, 200);
    const created = (await createRes.json()) as Record<string, any>;
    const token = created.device_token as string;

    const bytes = new Uint8Array([10, 20, 30, 40]);
    const digest = sha256(bytes);
    const putRes = await fetch(`${server.url}/v1/assets/${digest}`, {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/octet-stream",
      },
      body: bytes,
    });
    assert.equal(putRes.status, 200);

    const getRes = await fetch(`${server.url}/v1/assets/${digest}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    assert.equal(getRes.status, 200);
    assert.deepEqual(new Uint8Array(await getRes.arrayBuffer()), bytes);
  } finally {
    await server.close();
  }
});

function wrapAsyncDelayedD1(
  inner: D1DatabaseLike,
  delayMs: number
): D1DatabaseLike {
  const sleep = () => new Promise<void>((resolve) => setTimeout(resolve, delayMs));
  const wrapStmt = (stmt: D1PreparedStatementLike): D1PreparedStatementLike => ({
    bind(...values: unknown[]) {
      return wrapStmt(stmt.bind(...values));
    },
    async first<T = Record<string, unknown>>() {
      await sleep();
      return stmt.first<T>();
    },
    async all<T = Record<string, unknown>>() {
      await sleep();
      return stmt.all<T>();
    },
    async run() {
      await sleep();
      return stmt.run();
    },
  });
  return {
    prepare(query: string) {
      return wrapStmt(inner.prepare(query));
    },
  };
}

test("8. [P1-1] Concurrent async D1 pushes resolve atomically with 200 + 409 SYNC_CONFLICT and zero log split", async () => {
  const handle = createMemorySyncEnv();
  const asyncEnv: SyncWorkerEnv = {
    ...handle.env,
    DB: wrapAsyncDelayedD1(handle.db, 5),
  };

  const boot = await callJson(asyncEnv, "POST", "/v1/pair/create", {
    body: { device_id: "dev_a" },
  });
  const tokenA = boot.body.device_token as string;
  const claim = await callJson(asyncEnv, "POST", "/v1/pair/claim", {
    body: { pairing_code: boot.body.pairing_code, device_id: "dev_b" },
  });
  const tokenB = claim.body.device_token as string;

  // 8a. Concurrent create (rev 1, divergent digests) -> strictly one 200, one 409
  const cDocA = makeSamplePaper("paper_race_create", "并发建卷", "A 创建");
  const cDocB = makeSamplePaper("paper_race_create", "并发建卷", "B 创建");
  const [cResA, cResB] = await Promise.all([
    callJson(asyncEnv, "POST", "/v1/sync/push", {
      token: tokenA,
      body: createSyncEnvelope({
        paper_id: "paper_race_create",
        revision: 1,
        version_digest: computeSyncDigest(JSON.stringify(cDocA)),
        device_id: "dev_a",
        op: "upsert",
        document: cDocA,
      }),
    }),
    callJson(asyncEnv, "POST", "/v1/sync/push", {
      token: tokenB,
      body: createSyncEnvelope({
        paper_id: "paper_race_create",
        revision: 1,
        version_digest: computeSyncDigest(JSON.stringify(cDocB)),
        device_id: "dev_b",
        op: "upsert",
        document: cDocB,
      }),
    }),
  ]);
  const createStatuses = [cResA.status, cResB.status].sort((a, b) => a - b);
  assert.deepEqual(createStatuses, [200, 409]);
  const createConflict = cResA.status === 409 ? cResA : cResB;
  const createWinner = cResA.status === 200 ? cResA : cResB;
  assert.equal(createConflict.body.code, "SYNC_CONFLICT");
  assert.equal(createConflict.body.current.revision, 1);

  const createMeta = handle.db.papersMeta.get("paper_race_create")!;
  const createLogs = handle.db.syncLog.filter((l) => l.paper_id === "paper_race_create");
  assert.equal(createLogs.length, 1);
  assert.equal(createLogs[0].version_digest, createMeta.version_digest);
  assert.equal(createMeta.last_seq, createLogs[0].seq);
  assert.equal(createConflict.body.current.version_digest, createMeta.version_digest);
  assert.equal(createWinner.body.results[0].seq, createLogs[0].seq);

  // 8b. Concurrent update (rev 2 from rev 1, divergent digests) -> strictly one 200, one 409
  const baseDoc = makeSamplePaper("paper_race", "并发更新卷", "初始 v1");
  const baseDigest = computeSyncDigest(JSON.stringify(baseDoc));
  const seed = await callJson(asyncEnv, "POST", "/v1/sync/push", {
    token: tokenA,
    body: createSyncEnvelope({
      paper_id: "paper_race",
      revision: 1,
      version_digest: baseDigest,
      device_id: "dev_a",
      op: "upsert",
      document: baseDoc,
    }),
  });
  assert.equal(seed.status, 200);

  const uDocA = makeSamplePaper("paper_race", "并发更新卷", "设备 A 写入 v2");
  const uDocB = makeSamplePaper("paper_race", "并发更新卷", "设备 B 写入 v2");
  const uDigA = computeSyncDigest(JSON.stringify(uDocA));
  const uDigB = computeSyncDigest(JSON.stringify(uDocB));

  const [uResA, uResB] = await Promise.all([
    callJson(asyncEnv, "POST", "/v1/sync/push", {
      token: tokenA,
      body: createSyncEnvelope({
        paper_id: "paper_race",
        revision: 2,
        version_digest: uDigA,
        base_revision: 1,
        base_digest: baseDigest,
        device_id: "dev_a",
        op: "upsert",
        document: uDocA,
      }),
    }),
    callJson(asyncEnv, "POST", "/v1/sync/push", {
      token: tokenB,
      body: createSyncEnvelope({
        paper_id: "paper_race",
        revision: 2,
        version_digest: uDigB,
        base_revision: 1,
        base_digest: baseDigest,
        device_id: "dev_b",
        op: "upsert",
        document: uDocB,
      }),
    }),
  ]);

  const updateStatuses = [uResA.status, uResB.status].sort((a, b) => a - b);
  assert.deepEqual(updateStatuses, [200, 409]);

  const updateConflict = uResA.status === 409 ? uResA : uResB;
  const updateWinner = uResA.status === 200 ? uResA : uResB;
  assert.equal(updateConflict.body.code, "SYNC_CONFLICT");
  assert.equal(updateConflict.body.current.revision, 2);

  const updateMeta = handle.db.papersMeta.get("paper_race")!;
  const updateLogs = handle.db.syncLog.filter((l) => l.paper_id === "paper_race");
  assert.equal(updateLogs.length, 2);
  const winningLog = updateLogs[1];
  assert.equal(winningLog.revision, 2);
  assert.equal(winningLog.version_digest, updateMeta.version_digest);
  assert.equal(updateMeta.last_seq, winningLog.seq);
  assert.equal(updateConflict.body.current.version_digest, updateMeta.version_digest);
  assert.equal(updateWinner.body.results[0].seq, winningLog.seq);
});

test("9. [P1-2] After all devices are revoked, unauthenticated POST /v1/pair/create returns 401", async () => {
  const { env, db } = createMemorySyncEnv();

  // Initial empty DB allows bootstrap
  const boot = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_only" },
  });
  assert.equal(boot.status, 200);
  const tokenOnly = boot.body.device_token as string;

  // Store a private paper before revoking
  const doc = makeSamplePaper("paper_secret", "私密试卷", "不应被重新引导读取");
  assert.equal(
    (
      await callJson(env, "POST", "/v1/sync/push", {
        token: tokenOnly,
        body: createSyncEnvelope({
          paper_id: "paper_secret",
          revision: 1,
          version_digest: computeSyncDigest(JSON.stringify(doc)),
          device_id: "dev_only",
          op: "upsert",
          document: doc,
        }),
      })
    ).status,
    200
  );

  // Pair a second device, then revoke BOTH
  const claim = await callJson(env, "POST", "/v1/pair/claim", {
    body: { pairing_code: boot.body.pairing_code, device_id: "dev_second" },
  });
  assert.equal(claim.status, 200);
  const tokenSecond = claim.body.device_token as string;

  assert.equal(
    (
      await callJson(env, "POST", "/v1/devices/dev_only/revoke", {
        token: tokenSecond,
      })
    ).status,
    200
  );
  assert.equal(
    (
      await callJson(env, "POST", "/v1/devices/dev_second/revoke", {
        token: tokenSecond,
      })
    ).status,
    200
  );

  // Zero active devices, but historical devices exist -> unauth pair/create MUST return 401
  assert.equal(
    Array.from(db.devices.values()).filter((d) => d.revoked_at === null).length,
    0
  );
  assert.equal(db.devices.size, 2);

  const rebootstrap = await callJson(env, "POST", "/v1/pair/create", {
    body: { device_id: "dev_attacker" },
  });
  assert.equal(rebootstrap.status, 401);
  assert.equal(rebootstrap.body.device_token, undefined);
  assert.equal(db.devices.has("dev_attacker"), false);
  assert.equal(db.devices.size, 2);

  // Revoked token also cannot recreate pairing code
  const revokedCreate = await callJson(env, "POST", "/v1/pair/create", {
    token: tokenSecond,
    body: {},
  });
  assert.equal(revokedCreate.status, 401);
  assert.equal(revokedCreate.body.code, "DEVICE_REVOKED");
});
