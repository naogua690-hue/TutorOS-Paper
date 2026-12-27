import type { LocalSyncConfig } from "../localStore.ts";
import { formatRevokedMessage, isSyncConfigured, normalizeServerUrl, parseJsonSafe } from "./transport.ts";
import type { Transport } from "./transport.ts";
import { SyncClientError } from "./types.ts";
import type { ClaimPairingResult, PairingCodeResult, SyncDeviceInfo, SyncHealthResult } from "./types.ts";

export function deviceActions(transport: Transport) {
  const { storage, fetchWithTimeout, healthTimeoutMs, markConfigRevoked, requireActiveConfig } = transport;
  async function checkHealth(rawServerUrl?: string): Promise<SyncHealthResult> {
    let targetUrl: string;
    if (rawServerUrl !== undefined && rawServerUrl.trim().length > 0) {
      targetUrl = normalizeServerUrl(rawServerUrl);
    } else {
      const cfg = await requireActiveConfig();
      targetUrl = normalizeServerUrl(cfg.serverUrl);
    }
    const res = await fetchWithTimeout(
      `${targetUrl}/v1/health`,
      { method: "GET" },
      healthTimeoutMs
    );
    const body = await parseJsonSafe(res);
    if (!res.ok || body.ok !== true) {
      const errMsg = typeof body.error === "string" ? body.error : `健康检查失败 (${res.status})`;
      throw new SyncClientError(errMsg, res.status, typeof body.code === "string" ? body.code : undefined);
    }
    return {
      ok: true,
      service: typeof body.service === "string" ? body.service : "tutoros-paper-sync",
      timestamp: typeof body.timestamp === "string" ? body.timestamp : new Date().toISOString(),
    };
  }

  async function createPairingCode(opts?: {
    serverUrl?: string;
    deviceName?: string;
    ttlMs?: number;
    endpointHint?: string;
  }): Promise<PairingCodeResult> {
    const existingConfig = await storage.getSyncConfig();
    const targetUrl =
      opts?.serverUrl && opts.serverUrl.trim().length > 0
        ? normalizeServerUrl(opts.serverUrl)
        : existingConfig?.serverUrl
          ? normalizeServerUrl(existingConfig.serverUrl)
          : (() => {
              throw new SyncClientError("请先填写同步服务器地址");
            })();

    const canReuseToken =
      isSyncConfigured(existingConfig) &&
      !existingConfig.revoked &&
      normalizeServerUrl(existingConfig.serverUrl) === targetUrl;

    const deviceId = canReuseToken
      ? existingConfig.deviceId || (await storage.getOrCreateDeviceId())
      : await storage.getOrCreateDeviceId();

    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (canReuseToken) {
      headers.Authorization = `Bearer ${existingConfig.deviceToken}`;
    }

    const payload: Record<string, unknown> = {
      device_id: deviceId,
      device_name: opts?.deviceName?.trim() || existingConfig?.deviceName || "TutorOS Paper 设备",
    };
    if (opts?.ttlMs !== undefined) {
      payload.ttl_ms = opts.ttlMs;
    }
    if (opts?.endpointHint?.trim()) {
      payload.endpoint_hint = opts.endpointHint.trim();
    }

    const res = await fetchWithTimeout(`${targetUrl}/v1/pair/create`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    const body = await parseJsonSafe(res);

    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      if (canReuseToken) {
        const msg = formatRevokedMessage(code);
        await markConfigRevoked(existingConfig, msg);
        throw new SyncClientError(msg, 401, code);
      }
      throw new SyncClientError(
        "该同步服务器已绑定过设备。请在已绑定设备上生成配对码，再用「输入配对码绑定」接入本机。",
        401,
        code
      );
    }

    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `生成配对码失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    const result: PairingCodeResult = {
      pairing_code: String(body.pairing_code ?? ""),
      device_id: String(body.device_id ?? deviceId),
      issued_at: String(body.issued_at ?? ""),
      expires_at: String(body.expires_at ?? ""),
      bootstrapped: Boolean(body.bootstrapped),
      ...(typeof body.device_token === "string" ? { device_token: body.device_token } : {}),
      ...(typeof body.endpoint_hint === "string" ? { endpoint_hint: body.endpoint_hint } : {}),
    };

    if (result.bootstrapped && result.device_token) {
      await storage.saveSyncConfig({
        serverUrl: targetUrl,
        deviceToken: result.device_token,
        deviceId: result.device_id,
        deviceName: opts?.deviceName?.trim() || "本机设备",
        cursor: "0",
        lastSyncAt: null,
        autoSyncEnabled: true,
        revoked: false,
        lastError: null,
      });
    }

    return result;
  }

  async function claimPairingCode(
    rawServerUrl: string,
    rawPairingCode: string,
    opts?: { deviceName?: string }
  ): Promise<ClaimPairingResult> {
    const targetUrl = normalizeServerUrl(rawServerUrl);
    const code = rawPairingCode.trim().toUpperCase();
    if (!code) {
      throw new SyncClientError("请输入配对码");
    }
    const deviceId = await storage.getOrCreateDeviceId();
    const deviceName = opts?.deviceName?.trim() || "TutorOS Paper 设备";

    const res = await fetchWithTimeout(`${targetUrl}/v1/pair/claim`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pairing_code: code,
        device_id: deviceId,
        device_name: deviceName,
      }),
    });
    const body = await parseJsonSafe(res);
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `配对失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    const result: ClaimPairingResult = {
      device_id: String(body.device_id ?? deviceId),
      device_token: String(body.device_token ?? ""),
      name: typeof body.name === "string" ? body.name : deviceName,
      created_at: String(body.created_at ?? new Date().toISOString()),
      paired_from_device_id: String(body.paired_from_device_id ?? ""),
      ...(typeof body.endpoint_hint === "string" ? { endpoint_hint: body.endpoint_hint } : {}),
    };

    if (!result.device_token) {
      throw new SyncClientError("服务器未返回设备令牌", res.status);
    }

    await storage.saveSyncConfig({
      serverUrl: targetUrl,
      deviceToken: result.device_token,
      deviceId: result.device_id,
      deviceName: result.name ?? deviceName,
      cursor: "0",
      lastSyncAt: null,
      autoSyncEnabled: true,
      revoked: false,
      lastError: null,
    });

    return result;
  }

  async function listDevices(): Promise<SyncDeviceInfo[]> {
    const config = await requireActiveConfig();
    const serverUrl = normalizeServerUrl(config.serverUrl);
    const res = await fetchWithTimeout(`${serverUrl}/v1/devices`, {
      method: "GET",
      headers: { Authorization: `Bearer ${config.deviceToken}` },
    });
    const body = await parseJsonSafe(res);
    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      const msg = formatRevokedMessage(code);
      await markConfigRevoked(config, msg);
      throw new SyncClientError(msg, 401, code);
    }
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `获取设备列表失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }
    return Array.isArray(body.devices) ? (body.devices as SyncDeviceInfo[]) : [];
  }

  async function revokeDevice(
    targetDeviceId: string
  ): Promise<{ device_id: string; revoked_at: string; revoked: boolean }> {
    const config = await requireActiveConfig();
    const serverUrl = normalizeServerUrl(config.serverUrl);
    const res = await fetchWithTimeout(
      `${serverUrl}/v1/devices/${encodeURIComponent(targetDeviceId)}/revoke`,
      {
        method: "POST",
        headers: { Authorization: `Bearer ${config.deviceToken}` },
      }
    );
    const body = await parseJsonSafe(res);
    if (res.status === 401) {
      const code = typeof body.code === "string" ? body.code : "UNAUTHORIZED";
      const msg = formatRevokedMessage(code);
      await markConfigRevoked(config, msg);
      throw new SyncClientError(msg, 401, code);
    }
    if (!res.ok) {
      throw new SyncClientError(
        typeof body.error === "string" ? body.error : `吊销设备失败 (${res.status})`,
        res.status,
        typeof body.code === "string" ? body.code : undefined
      );
    }

    if (targetDeviceId === config.deviceId) {
      await markConfigRevoked(config, "本设备已被吊销，已暂停自动同步。");
    }

    return {
      device_id: String(body.device_id ?? targetDeviceId),
      revoked_at: String(body.revoked_at ?? new Date().toISOString()),
      revoked: Boolean(body.revoked ?? true),
    };
  }

  async function setAutoSyncEnabled(enabled: boolean): Promise<LocalSyncConfig | null> {
    const config = await storage.getSyncConfig();
    if (!config) return null;
    const next: LocalSyncConfig = {
      ...config,
      autoSyncEnabled: enabled && !config.revoked,
    };
    await storage.saveSyncConfig(next);
    return next;
  }

  return { checkHealth, createPairingCode, claimPairingCode, listDevices, revokeDevice, setAutoSyncEnabled };
}
