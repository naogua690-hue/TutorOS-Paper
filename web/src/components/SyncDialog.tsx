import { useCallback, useEffect, useState } from "react";
import {
  getDefaultSyncClient,
  isSyncConfigured,
  type LocalSyncConfig,
  type PairingCodeResult,
  type SyncDeviceInfo,
  type SyncRunResult,
} from "../syncClient";

export interface SyncDialogProps {
  open: boolean;
  onClose: () => void;
  onSyncResult?: (result: SyncRunResult) => void;
  onConfigChange?: (config: LocalSyncConfig | null) => void;
}

type UiSyncState =
  | "unconfigured"
  | "connected"
  | "syncing"
  | "conflict_kept_both"
  | "revoked"
  | "error";

function formatTime(iso: string | null | undefined): string {
  if (!iso) return "尚未同步";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");
  const sec = String(d.getSeconds()).padStart(2, "0");
  return `${mm}-${dd} ${hh}:${min}:${sec}`;
}

export function SyncDialog({
  open,
  onClose,
  onSyncResult,
  onConfigChange,
}: SyncDialogProps) {
  const [config, setConfig] = useState<LocalSyncConfig | null>(null);
  const [deviceId, setDeviceId] = useState<string>("");
  const [pendingCount, setPendingCount] = useState<number>(0);

  const [serverUrl, setServerUrl] = useState<string>("");
  const [deviceName, setDeviceName] = useState<string>("我的设备");
  const [pairingInput, setPairingInput] = useState<string>("");

  const [healthText, setHealthText] = useState<string | null>(null);
  const [pairingCode, setPairingCode] = useState<PairingCodeResult | null>(null);
  const [devices, setDevices] = useState<SyncDeviceInfo[]>([]);
  const [lastResult, setLastResult] = useState<SyncRunResult | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error" | "warn"; text: string } | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  const configured = isSyncConfigured(config);

  const refreshLocalState = useCallback(async () => {
    const client = getDefaultSyncClient();
    const [cfg, localId, outboxCount] = await Promise.all([
      client.getConfig(),
      client.getDeviceId(),
      client.getPendingOutboxCount(),
    ]);
    setConfig(cfg);
    setDeviceId(cfg?.deviceId || localId);
    setPendingCount(outboxCount);
    if (cfg?.serverUrl) {
      setServerUrl((prev) => prev || cfg.serverUrl);
    }
    if (cfg?.deviceName) {
      setDeviceName(cfg.deviceName);
    }
    onConfigChange?.(cfg);
    return cfg;
  }, [onConfigChange]);

  const refreshDevices = useCallback(async () => {
    const client = getDefaultSyncClient();
    try {
      const list = await client.listDevices();
      setDevices(list);
    } catch (err) {
      const cfg = await client.getConfig();
      setConfig(cfg);
      onConfigChange?.(cfg);
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "读取设备列表失败",
      });
    }
  }, [onConfigChange]);

  useEffect(() => {
    if (!open) return;
    setConfirmDisconnect(false);
    setFeedback(null);
    setHealthText(null);
    void refreshLocalState().then((cfg) => {
      if (isSyncConfigured(cfg) && !cfg.revoked) {
        void refreshDevices();
      } else {
        setDevices([]);
      }
    });
  }, [open, refreshLocalState, refreshDevices]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  let uiState: UiSyncState = "unconfigured";
  if (busy === "sync") {
    uiState = "syncing";
  } else if (config?.revoked || lastResult?.status === "revoked") {
    uiState = "revoked";
  } else if (lastResult?.status === "conflict_kept_both") {
    uiState = "conflict_kept_both";
  } else if (lastResult?.status === "error" || (configured && config?.lastError)) {
    uiState = "error";
  } else if (configured) {
    uiState = "connected";
  }

  const stateMeta: Record<UiSyncState, { label: string; className: string }> = {
    unconfigured: { label: "纯单机未配置", className: "badge-muted" },
    connected: { label: "已连接", className: "badge-saved" },
    syncing: { label: "同步中...", className: "badge-info" },
    conflict_kept_both: { label: "冲突保留双份", className: "badge-dirty" },
    revoked: { label: "已吊销", className: "badge-error" },
    error: { label: "同步异常", className: "badge-error" },
  };

  async function handleCheckHealth() {
    setBusy("health");
    setHealthText(null);
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      const res = await client.checkHealth(serverUrl);
      setHealthText(`连通正常（${res.service}）`);
      setFeedback({ kind: "ok", text: "同步服务器连通正常" });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "连接失败";
      setHealthText(null);
      setFeedback({ kind: "error", text: msg });
    } finally {
      setBusy(null);
    }
  }

  async function handleCreatePairingCode() {
    setBusy("pair_create");
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      const res = await client.createPairingCode({
        serverUrl: configured ? config!.serverUrl : serverUrl,
        deviceName,
      });
      setPairingCode(res);
      await refreshLocalState();
      if (res.bootstrapped) {
        setFeedback({
          kind: "ok",
          text: `已初始化本机并生成配对码：${res.pairing_code}（可在其他设备输入以配对）`,
        });
      } else {
        setFeedback({
          kind: "ok",
          text: `已生成新配对码：${res.pairing_code}`,
        });
      }
      await refreshDevices();
    } catch (err) {
      await refreshLocalState();
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "生成配对码失败",
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleClaimPairingCode() {
    setBusy("pair_claim");
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      const res = await client.claimPairingCode(serverUrl, pairingInput, { deviceName });
      setPairingInput("");
      setPairingCode(null);
      await refreshLocalState();
      await refreshDevices();
      setFeedback({
        kind: "ok",
        text: `设备配对成功（本机 ID：${res.device_id}），可点击「立即同步」拉取内容。`,
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "绑定配对码失败",
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleSyncNow() {
    setBusy("sync");
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      const res = await client.syncNow({ force: true });
      setLastResult(res);
      await refreshLocalState();
      onSyncResult?.(res);
      if (res.status === "conflict_kept_both") {
        setFeedback({ kind: "warn", text: res.message });
      } else if (res.status === "revoked" || res.status === "error") {
        setFeedback({ kind: "error", text: res.message });
      } else {
        setFeedback({ kind: "ok", text: res.message });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "同步失败";
      setFeedback({ kind: "error", text: msg });
    } finally {
      setBusy(null);
    }
  }

  async function handleToggleAutoSync(enabled: boolean) {
    const client = getDefaultSyncClient();
    const next = await client.setAutoSyncEnabled(enabled);
    setConfig(next);
    onConfigChange?.(next);
  }

  async function handleRevokeDevice(targetId: string) {
    setBusy(`revoke:${targetId}`);
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      await client.revokeDevice(targetId);
      const nextCfg = await refreshLocalState();
      if (targetId === deviceId || nextCfg?.revoked) {
        setFeedback({
          kind: "warn",
          text: "已吊销本机授权，自动同步已暂停。",
        });
        setDevices([]);
      } else {
        setFeedback({ kind: "ok", text: `已吊销设备 ${targetId}` });
        await refreshDevices();
      }
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "吊销设备失败",
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleDisconnect() {
    setBusy("disconnect");
    setFeedback(null);
    try {
      const client = getDefaultSyncClient();
      await client.disconnect();
      setConfig(null);
      setDevices([]);
      setPairingCode(null);
      setLastResult(null);
      setConfirmDisconnect(false);
      onConfigChange?.(null);
      await refreshLocalState();
      setFeedback({
        kind: "ok",
        text: "已断开多端同步，恢复纯单机模式（本地试卷与图片完整保留）。",
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "断开失败",
      });
    } finally {
      setBusy(null);
    }
  }

  async function handleCopyPairingCode() {
    if (!pairingCode?.pairing_code) return;
    try {
      await navigator.clipboard.writeText(pairingCode.pairing_code);
      setFeedback({ kind: "ok", text: "已复制配对码" });
    } catch {
      setFeedback({ kind: "warn", text: `配对码：${pairingCode.pairing_code}` });
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="多端同步"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal sync-modal">
        <div className="modal-header sync-modal-header">
          <div>
            <div className="sync-modal-title">多端同步 · 可选（自建 Cloudflare 同步）</div>
            <div className="muted">
              默认纯单机离线运行，零后台请求；仅在你主动配置并配对后才同步数据。
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose} aria-label="关闭同步弹窗">
            关闭
          </button>
        </div>

        <div className="modal-body sync-modal-body">
          {/* 当前状态概览 */}
          <section className="sync-section">
            <div className="sync-status-grid">
              <div className="sync-stat">
                <span className="muted">当前状态</span>
                <span className={`badge ${stateMeta[uiState].className}`}>
                  {stateMeta[uiState].label}
                </span>
              </div>
              <div className="sync-stat">
                <span className="muted">待同步队列</span>
                <strong>{pendingCount} 项</strong>
              </div>
              <div className="sync-stat">
                <span className="muted">上次同步</span>
                <span>{formatTime(config?.lastSyncAt)}</span>
              </div>
              <div className="sync-stat sync-stat-wide">
                <span className="muted">本机 device_id</span>
                <code className="sync-code">{deviceId || "生成中..."}</code>
              </div>
            </div>

            {feedback && (
              <div
                className={`sync-feedback sync-feedback-${feedback.kind}`}
                role="status"
              >
                {feedback.text}
              </div>
            )}

            {lastResult?.conflictCopies && lastResult.conflictCopies.length > 0 && (
              <div className="sync-conflict-list">
                <div className="sync-subtitle">已自动保留以下冲突副本（未覆盖原稿）：</div>
                {lastResult.conflictCopies.map((c) => (
                  <div key={c.conflictCopyId} className="sync-conflict-item">
                    <strong>{c.conflictCopyTitle}</strong>
                    <span className="muted">（ID: {c.conflictCopyId}）</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 服务器与配对 */}
          <section className="sync-section">
            <div className="sync-section-title">
              {configured ? "同步服务器" : "配置并配对自建同步服务器"}
            </div>
            <div className="sync-field">
              <label className="muted" htmlFor="sync-server-url">服务器地址</label>
              <div className="sync-inline-row">
                <input
                  id="sync-server-url"
                  type="url"
                  className="input"
                  placeholder="https://your-sync.workers.dev 或 http://127.0.0.1:8787"
                  value={configured ? config!.serverUrl : serverUrl}
                  disabled={configured || busy !== null}
                  onChange={(e) => setServerUrl(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy !== null || !(configured ? config!.serverUrl : serverUrl).trim()}
                  onClick={() => void handleCheckHealth()}
                >
                  {busy === "health" ? "检查中..." : "检查连通"}
                </button>
              </div>
              {healthText && <span className="muted sync-health-ok">{healthText}</span>}
            </div>

            {!configured && (
              <>
                <div className="sync-field">
                  <label className="muted" htmlFor="sync-device-name">本机设备名称</label>
                  <input
                    id="sync-device-name"
                    type="text"
                    className="input"
                    placeholder="如：台式机 / iPad / 手机"
                    value={deviceName}
                    disabled={busy !== null}
                    onChange={(e) => setDeviceName(e.target.value)}
                  />
                </div>

                <div className="sync-pair-actions">
                  <div className="sync-pair-box">
                    <div className="sync-subtitle">首台设备初始化</div>
                    <p className="muted">向空服务器注册本机并生成一次性配对码。</p>
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      disabled={busy !== null || !serverUrl.trim()}
                      onClick={() => void handleCreatePairingCode()}
                    >
                      {busy === "pair_create" ? "生成中..." : "生成配对码"}
                    </button>
                  </div>
                  <div className="sync-pair-box">
                    <div className="sync-subtitle">输入配对码绑定</div>
                    <div className="sync-inline-row">
                      <input
                        type="text"
                        className="input"
                        placeholder="如 ABCD-EFGH"
                        aria-label="配对码"
                        value={pairingInput}
                        disabled={busy !== null}
                        onChange={(e) => setPairingInput(e.target.value.toUpperCase())}
                      />
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busy !== null || !serverUrl.trim() || !pairingInput.trim()}
                        onClick={() => void handleClaimPairingCode()}
                      >
                        {busy === "pair_claim" ? "绑定中..." : "绑定"}
                      </button>
                    </div>
                  </div>
                </div>
              </>
            )}

            {configured && (
              <div className="sync-connected-controls">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy !== null}
                  onClick={() => void handleSyncNow()}
                >
                  {busy === "sync" ? "同步中..." : "立即同步"}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy !== null || Boolean(config?.revoked)}
                  onClick={() => void handleCreatePairingCode()}
                >
                  {busy === "pair_create" ? "生成中..." : "生成配对码"}
                </button>
                <label className="sync-toggle">
                  <input
                    type="checkbox"
                    checked={Boolean(config?.autoSyncEnabled && !config?.revoked)}
                    disabled={Boolean(config?.revoked) || busy !== null}
                    onChange={(e) => void handleToggleAutoSync(e.target.checked)}
                  />
                  <span>温和自动同步</span>
                </label>
              </div>
            )}

            {pairingCode && (
              <div className="sync-pairing-result">
                <div>
                  <span className="muted">配对码（一次性，有效期至 {formatTime(pairingCode.expires_at)}）：</span>
                  <div className="sync-pairing-code">{pairingCode.pairing_code}</div>
                </div>
                <button type="button" className="btn btn-sm" onClick={() => void handleCopyPairingCode()}>
                  复制
                </button>
              </div>
            )}
          </section>

          {/* 已配对设备列表 */}
          {configured && (
            <section className="sync-section">
              <div className="sync-section-head">
                <span className="sync-section-title">已配对设备</span>
                <button
                  type="button"
                  className="btn btn-xs"
                  disabled={busy !== null || Boolean(config?.revoked)}
                  onClick={() => void refreshDevices()}
                >
                  刷新列表
                </button>
              </div>
              {devices.length === 0 ? (
                <div className="muted">
                  {config?.revoked ? "本机已吊销，无法获取设备列表。" : "暂无设备记录或尚未加载。"}
                </div>
              ) : (
                <div className="sync-device-list">
                  {devices.map((dev) => {
                    const isSelf = dev.device_id === deviceId;
                    return (
                      <div key={dev.device_id} className="sync-device-row">
                        <div className="sync-device-info">
                          <div className="sync-device-name">
                            <strong>{dev.name || "未命名设备"}</strong>
                            {isSelf && <span className="badge badge-info">本机</span>}
                            {!dev.active && <span className="badge badge-error">已吊销</span>}
                          </div>
                          <div className="muted sync-device-meta">
                            <code>{dev.device_id}</code>
                            <span>最近活跃：{formatTime(dev.last_seen_at)}</span>
                          </div>
                        </div>
                        {dev.active && (
                          <button
                            type="button"
                            className="btn btn-xs btn-ghost-danger"
                            disabled={busy !== null}
                            onClick={() => void handleRevokeDevice(dev.device_id)}
                          >
                            {busy === `revoke:${dev.device_id}` ? "吊销中..." : "吊销"}
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </div>

        <div className="modal-footer sync-modal-footer">
          {configured && (
            <div className="sync-disconnect-group">
              {confirmDisconnect ? (
                <>
                  <span className="muted">仅清除本地同步配置，不删试卷</span>
                  <button
                    type="button"
                    className="btn btn-sm btn-danger"
                    disabled={busy !== null}
                    onClick={() => void handleDisconnect()}
                  >
                    确认断开
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setConfirmDisconnect(false)}
                  >
                    取消
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  disabled={busy !== null}
                  onClick={() => setConfirmDisconnect(true)}
                >
                  断开同步
                </button>
              )}
            </div>
          )}
          <button type="button" className="btn" onClick={onClose}>
            完成
          </button>
        </div>
      </div>
    </div>
  );
}
