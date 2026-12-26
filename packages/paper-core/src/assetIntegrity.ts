export const MAX_IMAGE_BYTES = 20 * 1024 * 1024;

export async function verifyAssetId(id: string, bytes: Uint8Array) {
  if (!/^[a-f0-9]{64}$/.test(id) || !bytes.length || bytes.length > MAX_IMAGE_BYTES)
    throw new Error("图片标识或大小无效");
  const digest = await crypto.subtle.digest("SHA-256", new Uint8Array(bytes));
  const actual = Array.from(new Uint8Array(digest), x => x.toString(16).padStart(2,"0")).join("");
  if (actual !== id) throw new Error("图片 SHA-256 校验不匹配");
}

export async function verifyBrowserImage(id: string, bytes: Uint8Array) {
  await verifyAssetId(id, bytes);
  const signature = String.fromCharCode(...bytes.subarray(0, 12));
  if (!signature.startsWith("\x89PNG\r\n\x1a\n") && !signature.startsWith("\xff\xd8\xff")
      && !(signature.startsWith("RIFF") && signature.slice(8) === "WEBP"))
    throw new Error("仅支持 PNG、JPEG 和 WebP");
  const img = new Image();
  const url = URL.createObjectURL(new Blob([new Uint8Array(bytes)]));
  try {
    img.src = url;
    await img.decode();
    if (!img.naturalWidth || img.naturalWidth * img.naturalHeight > 24_000_000)
      throw new Error("图片超过 2400 万像素");
  } finally {
    URL.revokeObjectURL(url);
  }
}
