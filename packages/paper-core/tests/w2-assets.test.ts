import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as local from "../../../web/src/localStore.ts";

test("offline batch decodes once per asset and validates before writes", async t => {
  let decoded = 0, writes = 0;
  globalThis.Image = class {
    naturalWidth = 1;
    naturalHeight = 1;
    async decode() { decoded++; }
  };
  globalThis.indexedDB = {open() {
    const request = { result: {transaction() {
      const tx = {objectStore: () => ({put() {
        writes++;
        const req = {};
        queueMicrotask(() => req.onsuccess?.());
        return req;
      }})};
      queueMicrotask(() => tx.oncomplete?.());
      return tx;
    }}};
    queueMicrotask(() => request.onsuccess());
    return request;
  }};
  t.after(() => { delete globalThis.Image; delete globalThis.indexedDB; });
  const assets = {};
  for (let i = 0; i < 64; i++) {
    const bytes = Uint8Array.of(137,80,78,71,13,10,26,10,i);
    assets[createHash("sha256").update(bytes).digest("hex")] = {bytes, ext: "png"};
  }
  const save = local.saveLocalAssets;
  await save(assets);
  assert.equal(decoded, 64);
  assert.equal(writes, 64);
  const bad = "0".repeat(64);
  await assert.rejects(save({...assets, [bad]: Object.values(assets)[0]}));
  await assert.rejects(local.saveImportedPaper({}, {...assets, [bad]: Object.values(assets)[0]}), /SHA-256/);
  await assert.rejects(local.saveLocalAsset(bad, Object.values(assets)[0].bytes));
  assert.equal(writes, 64);
});
