import { MAX_IMAGE_BYTES, verifyAssetId } from "../../../packages/paper-core/src/assetIntegrity.ts";
import { collectReferencedAssetIds } from "../../../packages/paper-core/src/bundle.ts";
import type { PaperDocument } from "../../../packages/paper-core/src/types.ts";
import type { SyncRun } from "./run.ts";
import { formatRevokedMessage, parseJsonSafe } from "./transport.ts";

export const SHA256_HEX_PATTERN = /^[0-9a-f]{64}$/;
export function isSha256Hex(value: string): boolean {
  return SHA256_HEX_PATTERN.test(value);
}

export function mimeForAssetExt(ext: string): string {
  const clean = ext.toLowerCase().replace(/^\./, "");
  if (clean === "jpg" || clean === "jpeg") return "image/jpeg";
  if (clean === "webp") return "image/webp";
  if (clean === "gif") return "image/gif";
  if (clean === "svg") return "image/svg+xml";
  return "image/png";
}

export function inferAssetExt(contentType: string | null): string {
  const ct = (contentType ?? "").toLowerCase();
  if (ct.includes("jpeg") || ct.includes("jpg")) return "jpg";
  if (ct.includes("webp")) return "webp";
  if (ct.includes("gif")) return "gif";
  if (ct.includes("svg")) return "svg";
  return "png";
}

export async function assetTransfers(run: SyncRun) {
  const { storage, fetchWithTimeout, counts, serverUrl, authHeaders, missingAssetSet } = run;
  const uploadedAssetSet = await storage.getUploadedAssetIds(serverUrl);
  let uploadedDirty = false;
  const flushUploadedAssets = async () => {
    if (uploadedDirty) {
      await storage.saveUploadedAssetIds(serverUrl, uploadedAssetSet);
      uploadedDirty = false;
    }
  };

  const ensureDocumentAssetsUploaded = async (
    doc: PaperDocument
  ): Promise<{ ok: true } | { ok: false; revoked?: string; error: string }> => {
    const ids = collectReferencedAssetIds(doc);
    for (const assetId of ids) {
      if (!isSha256Hex(assetId) || uploadedAssetSet.has(assetId)) {
        continue;
      }
      const localAsset = await storage.getAsset(assetId);
      if (!localAsset) {
        missingAssetSet.add(assetId);
        continue;
      }
      const bytesCopy = new Uint8Array(localAsset.bytes.byteLength);
      bytesCopy.set(localAsset.bytes);
      const putRes = await fetchWithTimeout(`${serverUrl}/v1/assets/${assetId}`, {
        method: "PUT",
        headers: {
          ...authHeaders,
          "Content-Type": mimeForAssetExt(localAsset.ext),
        },
        body: bytesCopy,
      });
      if (putRes.status === 401) {
        const body = await parseJsonSafe(putRes);
        return {
          ok: false,
          revoked: typeof body.code === "string" ? body.code : "UNAUTHORIZED",
          error: formatRevokedMessage(typeof body.code === "string" ? body.code : undefined),
        };
      }
      if (!putRes.ok) {
        const body = await parseJsonSafe(putRes);
        return {
          ok: false,
          error:
            typeof body.error === "string"
              ? `上传图片资产失败：${body.error}`
              : `上传图片资产失败 (${putRes.status})`,
        };
      }
      uploadedAssetSet.add(assetId);
      uploadedDirty = true;
      counts.uploadedAssets += 1;
    }
    await flushUploadedAssets();
    return { ok: true };
  };

  const ensureDocumentAssetsDownloaded = async (
    doc: PaperDocument
  ): Promise<{ ok: true } | { ok: false; revoked?: string }> => {
    const ids = collectReferencedAssetIds(doc);
    for (const assetId of ids) {
      if (!isSha256Hex(assetId)) {
        continue;
      }
      const existing = await storage.getAsset(assetId);
      if (existing) {
        continue;
      }
      try {
        const getRes = await fetchWithTimeout(`${serverUrl}/v1/assets/${assetId}`, {
          method: "GET",
          headers: authHeaders,
        });
        if (getRes.status === 401) {
          const body = await parseJsonSafe(getRes);
          return {
            ok: false,
            revoked: typeof body.code === "string" ? body.code : "UNAUTHORIZED",
          };
        }
        if (!getRes.ok) {
          missingAssetSet.add(assetId);
          continue;
        }
        if (Number(getRes.headers.get("content-length")) > MAX_IMAGE_BYTES) throw new Error("同步图片过大");
        if (!getRes.body) throw new Error("同步图片为空");
        const reader = getRes.body.getReader();
        let length = 0;
        const chunks: Uint8Array[] = [];
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          length += value.length;
          if (length > MAX_IMAGE_BYTES) {
            await reader.cancel();
            throw new Error("同步图片过大");
          }
          chunks.push(value);
        }
        const bytes = new Uint8Array(length);
        let offset = 0;
        for (const chunk of chunks) {
          bytes.set(chunk, offset);
          offset += chunk.length;
        }
        await verifyAssetId(assetId, bytes);
        const ext = inferAssetExt(getRes.headers.get("content-type"));
        await storage.saveAsset(assetId, bytes, ext);
        uploadedAssetSet.add(assetId);
        uploadedDirty = true;
        counts.downloadedAssets += 1;
      } catch {
        missingAssetSet.add(assetId);
      }
    }
    await flushUploadedAssets();
    return { ok: true };
  };

  return { ensureDocumentAssetsUploaded, ensureDocumentAssetsDownloaded, flushUploadedAssets };
}

export type Transfers = Awaited<ReturnType<typeof assetTransfers>>;
