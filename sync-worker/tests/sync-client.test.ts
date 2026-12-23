import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

import { startLocalSyncServer } from "../src/local-server.ts";
import {
  ackOutboxItem,
  addSection,
  computeSyncDigest,
  createEmptyDraft,
  createOfflineOutbox,
  enqueueOutboxChange,
  generateDeviceId,
  markOutboxAttemptFailed,
  updateQuestion,
  type OutboxItem,
  type PaperDocument,
} from "../../packages/paper-core/src/index.ts";
import {
  createSyncClient,
  type LocalSyncConfig,
  type SyncStorageAdapter,
} from "../../web/src/syncClient.ts";
import type { LocalAssetRecord, LocalPaperRecord } from "../../web/src/localStore.ts";

function sha256Hex(bytes: Uint8Array): string {
  return createHash("sha256").update(bytes).digest("hex");
}

function makePaperDoc(id: string, title: string, stem: string, assetId?: string): PaperDocument {
  let doc = createEmptyDraft("math", title);
  doc.meta.id = id;
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 5 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  doc = updateQuestion(doc, sec.id, grp.id, q.id, {
    stem,
    answers: ["A"],
    media: assetId ? [{ type: "image", asset_id: assetId, alt: "几何插图" }] : [],
  });
  return doc;
}

class MemoryDeviceStorage implements SyncStorageAdapter {
  deviceId: string;
  config: LocalSyncConfig | null = null;
  papers = new Map<string, LocalPaperRecord>();
  assets = new Map<string, LocalAssetRecord>();
  outbox = new Map<string, OutboxItem>();
  uploadedAssetsByServer = new Map<string, Set<string>>();

  constructor(deviceId = generateDeviceId("mem")) {
    this.deviceId = deviceId;
  }

  async getOrCreateDeviceId(): Promise<string> {
    return this.deviceId;
  }

  async getSyncConfig(): Promise<LocalSyncConfig | null> {
    return this.config ? { ...this.config } : null;
  }

  async saveSyncConfig(config: LocalSyncConfig): Promise<void> {
    this.config = { ...config };
  }

  async clearSyncConfig(): Promise<void> {
    if (this.config?.serverUrl) {
      this.uploadedAssetsByServer.delete(this.config.serverUrl);
    }
    this.config = null;
  }

  async getUploadedAssetIds(serverUrl: string): Promise<Set<string>> {
    return new Set(this.uploadedAssetsByServer.get(serverUrl) ?? []);
  }

  async saveUploadedAssetIds(serverUrl: string, ids: Set<string>): Promise<void> {
    this.uploadedAssetsByServer.set(serverUrl, new Set(ids));
  }

  async listOutbox(): Promise<OutboxItem[]> {
    return Array.from(this.outbox.values())
      .map((item) => ({ ...item }))
      .sort((a, b) => {
        const cmp = a.updated_at.localeCompare(b.updated_at);
        return cmp !== 0 ? cmp : a.paper_id.localeCompare(b.paper_id);
      });
  }

  async ackOutboxItem(paperId: string, ackedRevision: number): Promise<boolean> {
    const existing = this.outbox.get(paperId);
    if (!existing) return false;
    const next = ackOutboxItem(createOfflineOutbox([existing]), paperId, ackedRevision);
    if (next.items.length > 0) return false;
    this.outbox.delete(paperId);
    return true;
  }

  async markOutboxAttemptFailed(
    paperId: string,
    errorMessage: string,
    options?: Parameters<SyncStorageAdapter["markOutboxAttemptFailed"]>[2]
  ): Promise<OutboxItem | null> {
    const existing = this.outbox.get(paperId);
    if (!existing) return null;
    const next = markOutboxAttemptFailed(
      createOfflineOutbox([existing]),
      paperId,
      errorMessage,
      options
    );
    const updated = next.items[0] ?? null;
    if (updated) {
      this.outbox.set(paperId, updated);
    }
    return updated;
  }

  async getPaper(id: string): Promise<LocalPaperRecord | null> {
    const rec = this.papers.get(id);
    if (!rec) return null;
    return {
      ...rec,
      document: JSON.parse(JSON.stringify(rec.document)) as PaperDocument,
    };
  }

  async saveLocalPaper(
    doc: PaperDocument,
    expectedRevision?: number
  ): Promise<LocalPaperRecord> {
    const id = doc.meta.id || `local_${Date.now()}`;
    const existing = this.papers.get(id);
    const nextRevision = (existing?.revision ?? expectedRevision ?? 0) + 1;
    const updatedAt = new Date().toISOString();
    const baseDraft: PaperDocument = {
      ...JSON.parse(JSON.stringify(doc)),
      meta: {
        ...doc.meta,
        id,
        revision: nextRevision,
        updated_at: updatedAt,
      },
    };
    baseDraft.meta.version_digest = computeSyncDigest(JSON.stringify(baseDraft));

    const record: LocalPaperRecord = {
      id,
      title: baseDraft.meta.title || "未命名试卷",
      subject_id: baseDraft.meta.subject_id || "general",
      updated_at: updatedAt,
      revision: nextRevision,
      document: baseDraft,
    };
    this.papers.set(id, record);

    const existingOutbox = this.outbox.get(id);
    const nextState = enqueueOutboxChange(
      createOfflineOutbox(existingOutbox ? [existingOutbox] : []),
      {
        paper_id: id,
        revision: nextRevision,
        version_digest: baseDraft.meta.version_digest,
        updated_at: updatedAt,
        device_id: this.deviceId,
        op: "upsert",
        base_revision: existing?.revision,
        base_digest: existing?.document.meta.version_digest || undefined,
      }
    );
    if (nextState.items[0]) {
      this.outbox.set(id, nextState.items[0]);
    }
    return record;
  }

  async deleteLocalPaper(id: string): Promise<void> {
    const existing = this.papers.get(id);
    const existingOutbox = this.outbox.get(id);
    const nextRevision = (existing?.revision ?? existingOutbox?.revision ?? 0) + 1;
    const updatedAt = new Date().toISOString();
    const nextState = enqueueOutboxChange(
      createOfflineOutbox(existingOutbox ? [existingOutbox] : []),
      {
        paper_id: id,
        revision: nextRevision,
        version_digest: computeSyncDigest(`delete:${id}:${nextRevision}:${updatedAt}`),
        updated_at: updatedAt,
        device_id: this.deviceId,
        op: "delete",
        base_revision: existing?.revision,
        base_digest: existing?.document.meta.version_digest || undefined,
      }
    );
    this.papers.delete(id);
    if (nextState.items[0]) {
      this.outbox.set(id, nextState.items[0]);
    }
  }

  async applyRemoteUpsert(doc: PaperDocument): Promise<LocalPaperRecord> {
    const record: LocalPaperRecord = {
      id: doc.meta.id,
      title: doc.meta.title || "未命名试卷",
      subject_id: doc.meta.subject_id || "general",
      updated_at: doc.meta.updated_at || new Date().toISOString(),
      revision: doc.meta.revision || 1,
      document: JSON.parse(JSON.stringify(doc)) as PaperDocument,
    };
    this.papers.set(record.id, record);
    return record;
  }

  async applyRemoteDelete(id: string): Promise<void> {
    this.papers.delete(id);
  }

  async getAsset(assetId: string): Promise<LocalAssetRecord | null> {
    const rec = this.assets.get(assetId);
    if (!rec) return null;
    return { ...rec, bytes: new Uint8Array(rec.bytes) };
  }

  async saveAsset(assetId: string, bytes: Uint8Array, ext = "png"): Promise<LocalAssetRecord> {
    const rec: LocalAssetRecord = {
      asset_id: assetId,
      ext,
      bytes: new Uint8Array(bytes),
      updated_at: new Date().toISOString(),
    };
    this.assets.set(assetId, rec);
    return rec;
  }
}

test("1. Unconfigured client stays strictly offline with zero network calls", async () => {
  let fetchCalls = 0;
  const storage = new MemoryDeviceStorage("dev_offline_only");
  const client = createSyncClient({
    storage,
    fetchImpl: async () => {
      fetchCalls += 1;
      throw new Error("Should never call fetch when unconfigured");
    },
  });

  assert.equal(await client.isConfigured(), false);
  const res = await client.syncNow();
  assert.equal(res.status, "unconfigured");
  assert.equal(fetchCalls, 0);
});

test("2. Dual-device pairing, incremental push/pull, asset roundtrip, and zero outbox loop", async () => {
  const srv = await startLocalSyncServer({ port: 0 });
  try {
    const storageA = new MemoryDeviceStorage("dev_desktop_a");
    const storageB = new MemoryDeviceStorage("dev_mobile_b");
    const clientA = createSyncClient({ storage: storageA });
    const clientB = createSyncClient({ storage: storageB });

    // Health check
    const health = await clientA.checkHealth(srv.url);
    assert.equal(health.ok, true);

    // Pair Device A (bootstrap) -> Device B (claim)
    const pair = await clientA.createPairingCode({
      serverUrl: srv.url,
      deviceName: "台式机 A",
    });
    assert.equal(pair.bootstrapped, true);
    assert.ok(pair.pairing_code);
    assert.equal(await clientA.isConfigured(), true);

    const claim = await clientB.claimPairingCode(srv.url, pair.pairing_code, {
      deviceName: "平板 B",
    });
    assert.equal(claim.device_id, "dev_mobile_b");
    assert.equal(await clientB.isConfigured(), true);

    const devices = await clientA.listDevices();
    assert.equal(devices.length, 2);
    assert.ok(devices.every((d) => d.active));

    // Device A creates a paper with an image asset offline
    const fakePng = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4, 5, 6]);
    const assetSha = sha256Hex(fakePng);
    await storageA.saveAsset(assetSha, fakePng, "png");
    await storageA.saveLocalPaper(
      makePaperDoc("paper_img_1", "含图测试卷", "求阴影面积", assetSha),
      0
    );
    assert.equal((await storageA.listOutbox()).length, 1);

    // Device A pushes (uploads asset + paper, acks outbox)
    const syncA1 = await clientA.syncNow({ force: true });
    assert.equal(syncA1.status, "ok");
    assert.equal(syncA1.uploadedAssets, 1);
    assert.equal(syncA1.pushedCount, 1);
    assert.equal(syncA1.pendingOutboxCount, 0);

    // Device B pulls (downloads asset + applies paper WITHOUT re-enqueueing outbox!)
    const syncB1 = await clientB.syncNow({ force: true });
    assert.equal(syncB1.status, "ok");
    assert.equal(syncB1.pulledUpserts, 1);
    assert.equal(syncB1.downloadedAssets, 1);
    assert.equal(syncB1.pendingOutboxCount, 0);
    assert.equal((await storageB.listOutbox()).length, 0, "Remote pull must not write back to sync_outbox");

    const pulledDoc = await storageB.getPaper("paper_img_1");
    assert.ok(pulledDoc);
    assert.equal(pulledDoc.title, "含图测试卷");
    const pulledAsset = await storageB.getAsset(assetSha);
    assert.ok(pulledAsset);
    assert.deepEqual(Array.from(pulledAsset.bytes), Array.from(fakePng));

    // Delete propagation: A deletes -> B pulls delete
    await storageA.deleteLocalPaper("paper_img_1");
    const syncA2 = await clientA.syncNow({ force: true });
    assert.equal(syncA2.status, "ok");
    assert.equal(syncA2.pushedCount, 1);

    const syncB2 = await clientB.syncNow({ force: true });
    assert.equal(syncB2.status, "ok");
    assert.equal(syncB2.pulledDeletes, 1);
    assert.equal(await storageB.getPaper("paper_img_1"), null);
    assert.equal((await storageB.listOutbox()).length, 0);
  } finally {
    await srv.close();
  }
});

test("3. 409 concurrent conflict automatically calls resolveConflictKeepBoth and preserves both copies", async () => {
  const srv = await startLocalSyncServer({ port: 0 });
  try {
    const storageA = new MemoryDeviceStorage("dev_conflict_a");
    const storageB = new MemoryDeviceStorage("dev_conflict_b");
    const clientA = createSyncClient({ storage: storageA });
    const clientB = createSyncClient({ storage: storageB });

    const pair = await clientA.createPairingCode({ serverUrl: srv.url, deviceName: "A" });
    await clientB.claimPairingCode(srv.url, pair.pairing_code, { deviceName: "B" });

    // Both start synced at r1
    await storageA.saveLocalPaper(makePaperDoc("paper_cf_1", "期末模拟卷", "初始题干"), 0);
    assert.equal((await clientA.syncNow({ force: true })).status, "ok");
    assert.equal((await clientB.syncNow({ force: true })).pulledUpserts, 1);

    // Device A updates to r2 and pushes
    const aBase = (await storageA.getPaper("paper_cf_1"))!.document;
    const aEdited = updateQuestion(
      aBase,
      aBase.sections[0].id,
      aBase.sections[0].groups[0].id,
      aBase.sections[0].groups[0].questions[0].id,
      { stem: "设备 A 的修改" }
    );
    await storageA.saveLocalPaper(aEdited);
    assert.equal((await clientA.syncNow({ force: true })).status, "ok");

    // Device B edits offline from r1 -> r2
    const bBase = (await storageB.getPaper("paper_cf_1"))!.document;
    const bEdited = updateQuestion(
      bBase,
      bBase.sections[0].id,
      bBase.sections[0].groups[0].id,
      bBase.sections[0].groups[0].questions[0].id,
      { stem: "设备 B 的离线修改" }
    );
    await storageB.saveLocalPaper(bEdited);

    // Device B syncs -> hits 409 -> keep-both resolution
    const syncB = await clientB.syncNow({ force: true });
    assert.equal(syncB.status, "conflict_kept_both");
    assert.equal(syncB.conflictCopies.length, 1);
    const copyInfo = syncB.conflictCopies[0];
    assert.match(copyInfo.conflictCopyTitle, /（冲突副本）$/);
    assert.notEqual(copyInfo.conflictCopyId, "paper_cf_1");
    assert.equal(syncB.pendingOutboxCount, 0, "Conflict copy should be pushed immediately");

    // Verify Device B holds canonical remote AND local conflict copy
    const bCanonical = await storageB.getPaper("paper_cf_1");
    assert.ok(bCanonical);
    assert.equal(
      bCanonical.document.sections[0].groups[0].questions[0].stem,
      "设备 A 的修改"
    );

    const bCopy = await storageB.getPaper(copyInfo.conflictCopyId);
    assert.ok(bCopy);
    assert.equal(
      bCopy.document.sections[0].groups[0].questions[0].stem,
      "设备 B 的离线修改"
    );

    // Verify Device A also pulls the conflict copy
    const syncA = await clientA.syncNow({ force: true });
    assert.equal(syncA.status, "ok");
    const aCopy = await storageA.getPaper(copyInfo.conflictCopyId);
    assert.ok(aCopy);
    assert.equal(
      aCopy.document.sections[0].groups[0].questions[0].stem,
      "设备 B 的离线修改"
    );
  } finally {
    await srv.close();
  }
});

test("4. Revoked device receives 401 status, pauses autoSync, and can cleanly disconnect", async () => {
  const srv = await startLocalSyncServer({ port: 0 });
  try {
    const storageA = new MemoryDeviceStorage("dev_owner_a");
    const storageB = new MemoryDeviceStorage("dev_revoke_b");
    const clientA = createSyncClient({ storage: storageA });
    const clientB = createSyncClient({ storage: storageB });

    const pair = await clientA.createPairingCode({ serverUrl: srv.url, deviceName: "主机 A" });
    await clientB.claimPairingCode(srv.url, pair.pairing_code, { deviceName: "待吊销 B" });

    // Save a local paper on B to ensure disconnect doesn't delete local data
    await storageB.saveLocalPaper(makePaperDoc("paper_local_b", "本地保留卷", "本地题干"), 0);

    // Revoke B from A
    const revoked = await clientA.revokeDevice("dev_revoke_b");
    assert.equal(revoked.revoked, true);

    // B attempts to sync -> 401 DEVICE_REVOKED -> clear revoked state and pause autoSync
    const syncB = await clientB.syncNow({ force: true });
    assert.equal(syncB.status, "revoked");
    assert.match(syncB.message, /吊销|401/);

    const cfgAfterRevoke = await clientB.getConfig();
    assert.ok(cfgAfterRevoke);
    assert.equal(cfgAfterRevoke.revoked, true);
    assert.equal(cfgAfterRevoke.autoSyncEnabled, false);

    // Non-forced sync stays paused
    const syncPaused = await clientB.syncNow();
    assert.equal(syncPaused.status, "revoked");

    // Disconnect clears sync config but preserves local papers
    await clientB.disconnect();
    assert.equal(await clientB.isConfigured(), false);
    assert.ok(await storageB.getPaper("paper_local_b"));
  } finally {
    await srv.close();
  }
});
