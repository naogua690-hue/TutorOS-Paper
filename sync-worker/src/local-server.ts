/**
 * Minimal Node.js HTTP wrapper around handleSyncRequest for local Wave 3 integration.
 * Strictly binds to 127.0.0.1. Zero external dependencies.
 */

import http from "node:http";
import type { AddressInfo } from "node:net";
import { pathToFileURL } from "node:url";

import { handleSyncRequest, type SyncWorkerEnv } from "./index.ts";
import { createMemorySyncEnv } from "./memory-env.ts";

export interface LocalSyncServerOptions {
  port?: number;
  host?: string;
  env?: SyncWorkerEnv;
  corsAllowOrigin?: string;
}

export interface LocalSyncServerHandle {
  server: http.Server;
  url: string;
  host: string;
  port: number;
  env: SyncWorkerEnv;
  close(): Promise<void>;
}

const DEFAULT_HOST = "127.0.0.1";
const DEFAULT_PORT = 8787;

async function readNodeRequestBody(req: http.IncomingMessage): Promise<Uint8Array> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  return new Uint8Array(Buffer.concat(chunks));
}

export async function startLocalSyncServer(
  options: LocalSyncServerOptions = {}
): Promise<LocalSyncServerHandle> {
  const host = options.host ?? DEFAULT_HOST;
  const port = options.port ?? DEFAULT_PORT;
  const env =
    options.env ??
    createMemorySyncEnv({
      CORS_ALLOW_ORIGIN: options.corsAllowOrigin ?? "*",
    }).env;

  const server = http.createServer(async (req, res) => {
    try {
      const method = (req.method ?? "GET").toUpperCase();
      const rawUrl = req.url ?? "/";
      const reqUrl = new URL(rawUrl, `http://${host}:${port}`);

      const headers = new Headers();
      for (const [key, value] of Object.entries(req.headers)) {
        if (value === undefined) continue;
        if (Array.isArray(value)) {
          for (const item of value) {
            headers.append(key, item);
          }
        } else {
          headers.set(key, value);
        }
      }

      const hasBody = method !== "GET" && method !== "HEAD" && method !== "OPTIONS";
      const bodyBytes = hasBody ? await readNodeRequestBody(req) : undefined;
      const bodyCopy =
        bodyBytes && bodyBytes.byteLength > 0
          ? bodyBytes.buffer.slice(
              bodyBytes.byteOffset,
              bodyBytes.byteOffset + bodyBytes.byteLength
            )
          : undefined;

      const webRequest = new Request(reqUrl.toString(), {
        method,
        headers,
        body: bodyCopy,
      });

      const webResponse = await handleSyncRequest(webRequest, env);
      res.statusCode = webResponse.status;
      webResponse.headers.forEach((value, key) => {
        res.setHeader(key, value);
      });
      const outBuf = Buffer.from(await webResponse.arrayBuffer());
      res.end(outBuf);
    } catch (err) {
      res.statusCode = 500;
      res.setHeader("Content-Type", "application/json; charset=utf-8");
      const message = err instanceof Error ? err.message : "Internal server error";
      res.end(JSON.stringify({ ok: false, code: "LOCAL_SERVER_ERROR", error: message }));
    }
  });

  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, host, () => {
      server.off("error", reject);
      resolve();
    });
  });

  const addr = server.address() as AddressInfo;
  const actualPort = addr.port;
  const url = `http://${host}:${actualPort}`;

  return {
    server,
    url,
    host,
    port: actualPort,
    env,
    close() {
      return new Promise<void>((resolve, reject) => {
        server.close((err) => {
          if (err) reject(err);
          else resolve();
        });
      });
    },
  };
}

function parseCliPort(argv: string[]): number {
  const idx = argv.indexOf("--port");
  if (idx !== -1 && argv[idx + 1]) {
    const parsed = Number(argv[idx + 1]);
    if (Number.isInteger(parsed) && parsed >= 0 && parsed <= 65535) {
      return parsed;
    }
  }
  const envPort = process.env.PORT ? Number(process.env.PORT) : NaN;
  if (Number.isInteger(envPort) && envPort >= 0 && envPort <= 65535) {
    return envPort;
  }
  return DEFAULT_PORT;
}

const isDirectEntry =
  typeof process !== "undefined" &&
  process.argv[1] !== undefined &&
  import.meta.url === pathToFileURL(process.argv[1]).href;

if (isDirectEntry) {
  const port = parseCliPort(process.argv.slice(2));
  startLocalSyncServer({ port }).then((handle) => {
    console.log(`[tutoros-paper-sync] Local memory server listening on ${handle.url}`);
  });
}
