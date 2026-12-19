import type { PaperDocument } from "../../packages/paper-core/src/types";
import {
  ackOutboxItem,
  computeSyncDigest,
  createOfflineOutbox,
  enqueueOutboxChange,
  generateDeviceId,
  isValidSyncId,
  type OutboxItem,
} from "../../packages/paper-core/src/sync";

const DB_NAME = "tutoros-paper-local-v1";
const DB_VERSION = 2;
const PAPERS_STORE = "papers";
const ASSETS_STORE = "assets";
const OUTBOX_STORE = "sync_outbox";
const SYNC_META_STORE = "sync_meta";
const DEVICE_ID_KEY = "device_id";

interface SyncMetaRecord {
  key: string;
  value: string;
  updated_at: string;
}

export interface LocalPaperRecord {
  id: string;
  title: string;
  subject_id: string;
  updated_at: string;
  revision: number;
  document: PaperDocument;
}

export interface LocalAssetRecord {
  asset_id: string;
  ext: string;
  bytes: Uint8Array;
  updated_at: string;
}

export type LocalOutboxRecord = OutboxItem;

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(PAPERS_STORE)) {
        db.createObjectStore(PAPERS_STORE, { keyPath: "id" });
      }
      if (!db.objectStoreNames.contains(ASSETS_STORE)) {
        db.createObjectStore(ASSETS_STORE, { keyPath: "asset_id" });
      }
      if (!db.objectStoreNames.contains(OUTBOX_STORE)) {
        db.createObjectStore(OUTBOX_STORE, { keyPath: "paper_id" });
      }
      if (!db.objectStoreNames.contains(SYNC_META_STORE)) {
        db.createObjectStore(SYNC_META_STORE, { keyPath: "key" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("IndexedDB 打开失败"));
  });
}

export async function getOrCreateLocalDeviceId(): Promise<string> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(SYNC_META_STORE, "readwrite");
    const store = tx.objectStore(SYNC_META_STORE);
    const getReq = store.get(DEVICE_ID_KEY);
    getReq.onsuccess = () => {
      const existing = getReq.result as SyncMetaRecord | undefined;
      if (existing?.value && isValidSyncId(existing.value)) {
        resolve(existing.value);
        return;
      }
      const nextId = generateDeviceId("dev");
      const metaRecord: SyncMetaRecord = {
        key: DEVICE_ID_KEY,
        value: nextId,
        updated_at: new Date().toISOString(),
      };
      const putReq = store.put(metaRecord);
      putReq.onsuccess = () => resolve(nextId);
      putReq.onerror = () => reject(putReq.error ?? new Error("写入本地设备标识失败"));
    };
    getReq.onerror = () => reject(getReq.error ?? new Error("读取本地设备标识失败"));
  });
}

export async function listLocalOutbox(): Promise<LocalOutboxRecord[]> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(OUTBOX_STORE, "readonly");
    const store = tx.objectStore(OUTBOX_STORE);
    const req = store.getAll();
    req.onsuccess = () => {
      const items = (req.result as LocalOutboxRecord[]) ?? [];
      items.sort((a, b) => {
        const cmp = a.updated_at.localeCompare(b.updated_at);
        if (cmp !== 0) return cmp;
        return a.paper_id.localeCompare(b.paper_id);
      });
      resolve(items);
    };
    req.onerror = () => reject(req.error ?? new Error("读取本地同步队列失败"));
  });
}

export async function ackLocalOutboxItem(
  paperId: string,
  ackedRevision: number
): Promise<boolean> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(OUTBOX_STORE, "readwrite");
    const store = tx.objectStore(OUTBOX_STORE);
    const getReq = store.get(paperId);
    getReq.onsuccess = () => {
      const existing = getReq.result as LocalOutboxRecord | undefined;
      if (!existing) {
        resolve(false);
        return;
      }
      const nextState = ackOutboxItem(createOfflineOutbox([existing]), paperId, ackedRevision);
      if (nextState.items.length > 0) {
        resolve(false);
        return;
      }
      const delReq = store.delete(paperId);
      delReq.onsuccess = () => resolve(true);
      delReq.onerror = () => reject(delReq.error ?? new Error("确认本地同步队列项失败"));
    };
    getReq.onerror = () => reject(getReq.error ?? new Error("读取本地同步队列项失败"));
  });
}

export async function listLocalPapers(): Promise<LocalPaperRecord[]> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PAPERS_STORE, "readonly");
    const store = tx.objectStore(PAPERS_STORE);
    const req = store.getAll();
    req.onsuccess = () => {
      const items = (req.result as LocalPaperRecord[]) ?? [];
      items.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
      resolve(items);
    };
    req.onerror = () => reject(req.error ?? new Error("读取本地试卷列表失败"));
  });
}

export async function getLocalPaper(id: string): Promise<LocalPaperRecord | null> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PAPERS_STORE, "readonly");
    const store = tx.objectStore(PAPERS_STORE);
    const req = store.get(id);
    req.onsuccess = () => resolve((req.result as LocalPaperRecord | undefined) ?? null);
    req.onerror = () => reject(req.error ?? new Error("读取本地试卷失败"));
  });
}

export async function saveLocalPaper(
  doc: PaperDocument,
  expectedRevision?: number
): Promise<LocalPaperRecord> {
  const existing = doc.meta.id ? await getLocalPaper(doc.meta.id) : null;
  const deviceId = await getOrCreateLocalDeviceId();
  const nextRevision = (existing?.revision ?? expectedRevision ?? 0) + 1;
  const id = doc.meta.id || `local_${Date.now()}`;
  const updatedAt = new Date().toISOString();
  const normalizedDoc: PaperDocument = {
    ...doc,
    meta: {
      ...doc.meta,
      id,
      revision: nextRevision,
      updated_at: updatedAt,
      version_digest: computeSyncDigest(
        JSON.stringify({
          ...doc,
          meta: {
            ...doc.meta,
            id,
            revision: nextRevision,
            updated_at: updatedAt,
          },
        })
      ),
    },
  };
  const record: LocalPaperRecord = {
    id,
    title: normalizedDoc.meta.title || "未命名试卷",
    subject_id: normalizedDoc.meta.subject_id || "general",
    updated_at: updatedAt,
    revision: nextRevision,
    document: normalizedDoc,
  };

  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction([PAPERS_STORE, OUTBOX_STORE], "readwrite");
    const paperStore = tx.objectStore(PAPERS_STORE);
    const outboxStore = tx.objectStore(OUTBOX_STORE);

    tx.oncomplete = () => resolve(record);
    tx.onerror = () => reject(tx.error ?? new Error("保存本地试卷失败"));

    const getOutboxReq = outboxStore.get(id);
    getOutboxReq.onsuccess = () => {
      const existingOutbox = getOutboxReq.result as LocalOutboxRecord | undefined;
      const baseState = createOfflineOutbox(existingOutbox ? [existingOutbox] : []);
      const nextState = enqueueOutboxChange(baseState, {
        paper_id: id,
        revision: nextRevision,
        version_digest: normalizedDoc.meta.version_digest,
        updated_at: updatedAt,
        device_id: deviceId,
        op: "upsert",
        base_revision: existing?.revision,
        base_digest: existing?.document?.meta?.version_digest || undefined,
      });
      paperStore.put(record);
      if (nextState.items[0]) {
        outboxStore.put(nextState.items[0]);
      }
    };
    getOutboxReq.onerror = () => reject(getOutboxReq.error ?? new Error("读取本地同步队列失败"));
  });
}

export async function deleteLocalPaper(id: string): Promise<void> {
  const existing = await getLocalPaper(id);
  const deviceId = await getOrCreateLocalDeviceId();
  const updatedAt = new Date().toISOString();

  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction([PAPERS_STORE, OUTBOX_STORE], "readwrite");
    const paperStore = tx.objectStore(PAPERS_STORE);
    const outboxStore = tx.objectStore(OUTBOX_STORE);

    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error("删除本地试卷失败"));

    const getOutboxReq = outboxStore.get(id);
    getOutboxReq.onsuccess = () => {
      const existingOutbox = getOutboxReq.result as LocalOutboxRecord | undefined;
      const baseRev = existing?.revision ?? existingOutbox?.revision ?? 0;
      const nextRevision = baseRev + 1;
      const baseState = createOfflineOutbox(existingOutbox ? [existingOutbox] : []);
      const tombstoneDigest = computeSyncDigest(`delete:${id}:${nextRevision}:${updatedAt}`);
      const nextState = enqueueOutboxChange(baseState, {
        paper_id: id,
        revision: nextRevision,
        version_digest: tombstoneDigest,
        updated_at: updatedAt,
        device_id: deviceId,
        op: "delete",
        base_revision: existing?.revision,
        base_digest: existing?.document?.meta?.version_digest || undefined,
      });
      paperStore.delete(id);
      if (nextState.items[0]) {
        outboxStore.put(nextState.items[0]);
      }
    };
    getOutboxReq.onerror = () => reject(getOutboxReq.error ?? new Error("读取本地同步队列失败"));
  });
}

export async function getLocalAsset(assetId: string): Promise<LocalAssetRecord | null> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(ASSETS_STORE, "readonly");
    const store = tx.objectStore(ASSETS_STORE);
    const req = store.get(assetId);
    req.onsuccess = () => resolve((req.result as LocalAssetRecord | undefined) ?? null);
    req.onerror = () => reject(req.error ?? new Error("读取本地图片资产失败"));
  });
}

export async function saveLocalAsset(
  assetId: string,
  bytes: Uint8Array,
  ext = "png"
): Promise<LocalAssetRecord> {
  const record: LocalAssetRecord = {
    asset_id: assetId,
    ext,
    bytes,
    updated_at: new Date().toISOString(),
  };
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(ASSETS_STORE, "readwrite");
    const store = tx.objectStore(ASSETS_STORE);
    const req = store.put(record);
    req.onsuccess = () => resolve(record);
    req.onerror = () => reject(req.error ?? new Error("保存本地图片资产失败"));
  });
}
