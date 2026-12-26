import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { buildStoredZip, parseZip } from "../src/zip.ts";
import { verifyAssetId } from "../src/assetIntegrity.ts";

test("asset digest checked before storage", async () => {
  const bytes = new Uint8Array([1,2,3]);
  const id = createHash("sha256").update(bytes).digest("hex");
  await verifyAssetId(id, bytes);
  await assert.rejects(verifyAssetId(id, new Uint8Array([3,2,1])), /SHA-256/);
});
test("zip duplicate and corrupt entry", async () => {
  const item = {name:"paper.json", data:new Uint8Array([1,2,3])};
  await assert.rejects(parseZip(buildStoredZip([item,item])), /重复/);
  const raw = buildStoredZip([item]);
  raw[30 + item.name.length] ^= 1;
  await assert.rejects(parseZip(raw), /校验/);
});
