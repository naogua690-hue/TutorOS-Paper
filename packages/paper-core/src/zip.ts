/**
 * Pure TypeScript ZIP builder (STORED) and reader (STORED + DEFLATED).
 * Zero Node-only APIs, zero external dependencies.
 */

const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i++) {
  let c = i;
  for (let k = 0; k < 8; k++) {
    c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  CRC_TABLE[i] = c >>> 0;
}

export function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function concatBytes(chunks: Uint8Array[]): Uint8Array {
  let total = 0;
  for (const c of chunks) total += c.length;
  const out = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

function u16(v: number): Uint8Array {
  return new Uint8Array([v & 0xff, (v >>> 8) & 0xff]);
}

function u32(v: number): Uint8Array {
  return new Uint8Array([v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, (v >>> 24) & 0xff]);
}

function readU16(bytes: Uint8Array, offset: number): number {
  return bytes[offset] | (bytes[offset + 1] << 8);
}

function readU32(bytes: Uint8Array, offset: number): number {
  return (
    (bytes[offset] |
      (bytes[offset + 1] << 8) |
      (bytes[offset + 2] << 16) |
      (bytes[offset + 3] << 24)) >>>
    0
  );
}

export interface ZipEntry {
  name: string;
  data: Uint8Array;
}

export function buildStoredZip(entries: ZipEntry[]): Uint8Array {
  const enc = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBytes = enc.encode(entry.name);
    const data = entry.data;
    const crc = crc32(data);
    const size = data.length;

    const localHeader = concatBytes([
      u32(0x04034b50),
      u16(20),
      u16(0x0800), // UTF-8 filename flag
      u16(0), // method: store
      u16(0),
      u16(0),
      u32(crc),
      u32(size),
      u32(size),
      u16(nameBytes.length),
      u16(0),
      nameBytes,
    ]);
    localParts.push(localHeader, data);

    const centralHeader = concatBytes([
      u32(0x02014b50),
      u16(20),
      u16(20),
      u16(0x0800),
      u16(0),
      u16(0),
      u16(0),
      u32(crc),
      u32(size),
      u32(size),
      u16(nameBytes.length),
      u16(0),
      u16(0),
      u16(0),
      u16(0),
      u32(0),
      u32(offset),
      nameBytes,
    ]);
    centralParts.push(centralHeader);
    offset += localHeader.length + size;
  }

  const centralDir = concatBytes(centralParts);
  const eocd = concatBytes([
    u32(0x06054b50),
    u16(0),
    u16(0),
    u16(entries.length),
    u16(entries.length),
    u32(centralDir.length),
    u32(offset),
    u16(0),
  ]);

  return concatBytes([...localParts, centralDir, eocd]);
}

async function inflateRaw(compressed: Uint8Array, size: number): Promise<Uint8Array> {
  if (typeof DecompressionStream === "undefined") {
    throw new Error("当前运行环境不支持 deflate-raw 解压");
  }
  const copy = new Uint8Array(compressed.byteLength);
  copy.set(compressed);
  const ds = new DecompressionStream("deflate-raw");
  const stream = new Blob([copy]).stream().pipeThrough(ds);
  const reader = stream.getReader();
  const result = new Uint8Array(size);
  let used = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    if (used + value.length > size) {
      await reader.cancel();
      throw new Error("ZIP 展开量超出声明");
    }
    result.set(value, used);
    used += value.length;
  }
  if (used !== size) throw new Error("ZIP 展开量与声明不符");
  return result;
}

export async function parseZip(zipBytes: Uint8Array): Promise<Record<string, Uint8Array>> {
  if (zipBytes.length < 22) {
    throw new Error("无效的 ZIP 文件：文件过短");
  }

  // Locate End of Central Directory (0x06054b50)
  let eocdOffset = -1;
  const minOffset = Math.max(0, zipBytes.length - 65557);
  for (let i = zipBytes.length - 22; i >= minOffset; i--) {
    if (readU32(zipBytes, i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error("无效的 ZIP 文件：缺少中央目录结束标记");
  }

  const totalEntries = readU16(zipBytes, eocdOffset + 10);
  const cdOffset = readU32(zipBytes, eocdOffset + 16);
  const dec = new TextDecoder();
  if (zipBytes.length > 100 * 1024 * 1024 || totalEntries > 500) throw new Error("ZIP 体积或条目数超限");
  const files: Record<string, Uint8Array> = Object.create(null);
  let expanded = 0;

  let ptr = cdOffset;
  for (let idx = 0; idx < totalEntries; idx++) {
    if (ptr + 46 > zipBytes.length || readU32(zipBytes, ptr) !== 0x02014b50) {
      throw new Error("无效的 ZIP 文件：中央目录头损坏");
    }
    const size = readU32(zipBytes, ptr + 24);
    const crc = readU32(zipBytes, ptr + 16);
    const method = readU16(zipBytes, ptr + 10);
    const compressedSize = readU32(zipBytes, ptr + 20);
    const nameLen = readU16(zipBytes, ptr + 28);
    const extraLen = readU16(zipBytes, ptr + 30);
    const commentLen = readU16(zipBytes, ptr + 32);
    const localHeaderOffset = readU32(zipBytes, ptr + 42);
    const name = dec.decode(zipBytes.subarray(ptr + 46, ptr + 46 + nameLen));
    ptr += 46 + nameLen + extraLen + commentLen;

    if (name.endsWith("/")) continue;
    if (name in files || /(^\/|\\|(^|\/)\.\.?(\/|$))/.test(name)) throw new Error("ZIP 条目重复或路径无效");
    expanded += size;
    if (size > (name.endsWith(".json") ? 16 : 20) * 1024 * 1024 || expanded > 300 * 1024 * 1024)
      throw new Error("ZIP 展开量过大");

    if (localHeaderOffset + 30 > zipBytes.length || readU32(zipBytes, localHeaderOffset) !== 0x04034b50) {
      throw new Error(`无效的 ZIP 文件：本地文件头损坏 (${name})`);
    }
    const localNameLen = readU16(zipBytes, localHeaderOffset + 26);
    const localExtraLen = readU16(zipBytes, localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
    const dataEnd = dataStart + compressedSize;
    if (dataEnd > zipBytes.length) {
      throw new Error(`无效的 ZIP 文件：条目数据越界 (${name})`);
    }
    const rawSlice = zipBytes.subarray(dataStart, dataEnd);

    if (method === 0) {
      if (compressedSize !== size) throw new Error("ZIP 大小不一致");
      files[name] = new Uint8Array(rawSlice);
    } else if (method === 8) {
      files[name] = await inflateRaw(rawSlice, size);
    } else {
      throw new Error(`不支持的 ZIP 压缩方式 (${method}): ${name}`);
    }
    if (crc32(files[name]) !== crc) throw new Error("ZIP 条目校验失败");
  }

  return files;
}
