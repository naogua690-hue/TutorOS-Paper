import type { PaperDocument } from "../../packages/paper-core/src/types";

const DB_NAME = "tutoros-paper-local-v1";
const DB_VERSION = 1;
const PAPERS_STORE = "papers";
const ASSETS_STORE = "assets";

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
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("IndexedDB 打开失败"));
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
  const nextRevision = (existing?.revision ?? expectedRevision ?? 0) + 1;
  const id = doc.meta.id || `local_${Date.now()}`;
  const normalizedDoc: PaperDocument = {
    ...doc,
    meta: {
      ...doc.meta,
      id,
      revision: nextRevision,
      updated_at: new Date().toISOString(),
    },
  };
  const record: LocalPaperRecord = {
    id,
    title: normalizedDoc.meta.title || "未命名试卷",
    subject_id: normalizedDoc.meta.subject_id || "general",
    updated_at: normalizedDoc.meta.updated_at || new Date().toISOString(),
    revision: nextRevision,
    document: normalizedDoc,
  };

  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PAPERS_STORE, "readwrite");
    const store = tx.objectStore(PAPERS_STORE);
    const req = store.put(record);
    req.onsuccess = () => resolve(record);
    req.onerror = () => reject(req.error ?? new Error("保存本地试卷失败"));
  });
}

export async function deleteLocalPaper(id: string): Promise<void> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(PAPERS_STORE, "readwrite");
    const store = tx.objectStore(PAPERS_STORE);
    const req = store.delete(id);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error ?? new Error("删除本地试卷失败"));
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
