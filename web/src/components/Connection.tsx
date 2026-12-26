import { isBackdropClick } from "./dialogBackdrop"
import { useCallback, useEffect, useRef, useState } from "react"

export interface AiProviderPreset {
  id: string
  name: string
  base_url: string
  key_url?: string
  models: Array<{ id: string; name: string; use?: string }>
}

const FALLBACK_PRESETS: AiProviderPreset[] = [
  {
    id: "DeepSeek",
    name: "DeepSeek",
    base_url: "https://api.deepseek.com",
    key_url: "https://platform.deepseek.com/api_keys",
    models: [
      { id: "deepseek-v4-flash", name: "DeepSeek V4 Flash", use: "日常练习和普通组卷" },
      { id: "deepseek-v4-pro", name: "DeepSeek V4 Pro", use: "理科推理强，适合复杂题目" },
    ],
  },
  {
    id: "Qwen",
    name: "通义千问（阿里云百炼）",
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    models: [
      { id: "qwen3.6-plus", name: "千问 3.6 Plus" },
      { id: "qwen-plus", name: "千问 Plus" },
    ],
  },
  {
    id: "Kimi",
    name: "Kimi（月之暗面）",
    base_url: "https://api.moonshot.cn/v1",
    models: [
      { id: "kimi-k2.5", name: "Kimi K2.5" },
      { id: "moonshot-v1-128k", name: "Moonshot V1 128K" },
    ],
  },
  {
    id: "OpenAI",
    name: "OpenAI",
    base_url: "https://api.openai.com/v1",
    models: [
      { id: "gpt-6-luna", name: "GPT-6 Luna" },
      { id: "gpt-6.2-sol", name: "GPT-6.2 Sol" },
    ],
  },
  {
    id: "Gemini",
    name: "Google Gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
    models: [
      { id: "gemini-3.5-flash-lite", name: "Gemini 3.5 Flash-Lite" },
      { id: "gemini-4-hydrogen", name: "Gemini 4 Hydrogen" },
    ],
  },
  {
    id: "Custom",
    name: "其他 AI 服务",
    base_url: "",
    models: [],
  },
]

interface AiStatusData {
  available?: boolean
  model?: string
  provider?: string
  base_url?: string
  source?: string
  has_own_key?: boolean
  masked_key?: string
  reason?: string
}

export function useConnection(offline: boolean) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [model, setModel] = useState("")
  const [source, setSource] = useState("")
  const [hasOwnKey, setHasOwnKey] = useState(false)
  const [maskedKey, setMaskedKey] = useState("")
  const [message, setMessage] = useState("正在检查本机设置…")
  const [open, setOpen] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  const [presets, setPresets] = useState<AiProviderPreset[]>(FALLBACK_PRESETS)
  const [provider, setProvider] = useState("DeepSeek")
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com")
  const [modelInput, setModelInput] = useState("deepseek-v4-flash")
  const [apiKey, setApiKey] = useState("")

  const applyStatus = useCallback((x: AiStatusData) => {
    const activeModel = x.model || ""
    setModel(activeModel)
    setSource(x.source || "")
    setHasOwnKey(Boolean(x.has_own_key))
    setMaskedKey(x.masked_key || "")
    if (x.provider) setProvider(x.provider)
    if (x.base_url) setBaseUrl(x.base_url)
    if (activeModel) setModelInput(activeModel)
    setMessage(
      activeModel
        ? "已连接 AI · 直接出题按用量计费"
        : x.reason === "configuration"
          ? "本机设置读取失败，可重新设置。"
          : "免费整理提示词，连接后可在这里直接出题。"
    )
  }, [])

  const check = useCallback(async () => {
    try {
      if (offline) throw Error()
      const r = await fetch("/api/ai/status", { cache: "no-store" })
      if (!r.ok) {
        setModel("")
        setMessage(r.status === 404 ? "请更新并重新打开 Paper。" : "暂时无法读取 AI 设置。")
        return
      }
      const x = (await r.json()) as AiStatusData
      applyStatus(x)
    } catch {
      setModel("")
      setMessage("暂时无法连接 AI，仍可免费生成提示词或粘贴试题。")
    }
  }, [offline, applyStatus])

  const loadPresets = useCallback(async () => {
    if (offline) return
    try {
      const r = await fetch("/api/ai/providers", { cache: "no-store" })
      if (!r.ok) return
      const data = await r.json()
      if (Array.isArray(data.providers) && data.providers.length > 0) {
        setPresets(data.providers)
      }
      if (data.current) {
        applyStatus(data.current as AiStatusData)
      }
    } catch {
      // Keep fallback presets quietly
    }
  }, [offline, applyStatus])

  useEffect(() => {
    void check()
    window.addEventListener("focus", check)
    return () => window.removeEventListener("focus", check)
  }, [check])

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      void loadPresets()
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open, loadPresets])

  const activePreset = presets.find((p) => p.id === provider) || presets[presets.length - 1]

  function selectProvider(nextId: string) {
    setApiKey("")
    setProvider(nextId)
    setError("")
    setNotice("")
    const found = presets.find((p) => p.id === nextId)
    if (found) {
      if (found.base_url) setBaseUrl(found.base_url)
      if (found.models.length > 0) setModelInput(found.models[0].id)
    }
  }

  async function saveConfig() {
    setSaving(true)
    setError("")
    setNotice("")
    try {
      const r = await fetch("/api/ai/config", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Paper-Action": "config",
        },
        body: JSON.stringify({
          provider,
          base_url: baseUrl.trim(),
          model: modelInput.trim(),
          api_key: apiKey.trim() || undefined,
        }),
      })
      const data = await r.json()
      if (!r.ok) throw Error(data.detail || "未能保存设置。")
      setApiKey("")
      applyStatus(data as AiStatusData)
      setNotice("已加密保存，立即生效。")
    } catch (e) {
      setError(e instanceof Error ? e.message : "未能保存设置。")
    } finally {
      setSaving(false)
    }
  }

  async function resetToTutoros() {
    setSaving(true)
    setError("")
    setNotice("")
    try {
      const r = await fetch("/api/ai/reset", {
        method: "POST",
        headers: { "X-Paper-Action": "reset" },
      })
      const data = await r.json()
      if (!r.ok) throw Error(data.detail || "未能恢复。")
      setApiKey("")
      applyStatus(data as AiStatusData)
      setNotice("已清除本机保存的访问码。")
    } catch (e) {
      setError(e instanceof Error ? e.message : "未能恢复。")
    } finally {
      setSaving(false)
    }
  }

  async function setup() {
    setWaiting(true)
    setError("")
    setNotice("")
    try {
      const r = await fetch("/api/ai/setup", { method: "POST", headers: { "X-Paper-Action": "setup" } })
      const result = await r.json()
      if (!r.ok) throw Error(r.status === 404 ? "请重新打开新版 Paper。" : result.detail)
      await check()
      if (result.saved) setOpen(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : "请重启桌面端。")
    } finally {
      setWaiting(false)
    }
  }

  const openSettings = useCallback(() => {
    setError("")
    setNotice("")
    setOpen(true)
  }, [])

  const panel = (
    <div className="connection">
      {message}{" "}
      <button type="button" className="connectionTrigger" aria-expanded={open} onClick={() => { setOpen(!open); setError(""); setNotice("") }}>
        {model ? "AI 设置" : "连接本机 AI"}
      </button>
      <dialog
        ref={dialogRef}
        className="methodDesk connectDialog"
        aria-label="连接 AI"
        onClose={() => setOpen(false)}
        onClick={e => { if (isBackdropClick(e)) setOpen(false) }}
      >
        <header>
          <strong>连接出题 AI</strong>
          <button
            type="button"
            className="dialogClose"
            aria-label="关闭 AI 设置"
            title="关闭（Esc）"
            onClick={() => setOpen(false)}
          >
            ×
          </button>
        </header>
        <p className="connectHint">
          选择服务商，或填写其他 AI 服务的地址。访问码保存在本机，调用时会发送给选定的服务。Windows 下自动加密。保存不扣费，直接出题按用量计费。
        </p>
        <div className="connectFields">
          <label>
            选择服务商
            <select value={provider} onChange={(e) => selectProvider(e.target.value)} disabled={saving || offline}>
              {presets.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
          </label>
          <label>
            服务地址
            <input
              value={baseUrl}
              onChange={(e) => { setBaseUrl(e.target.value); setApiKey("") }}
              placeholder="https://api.deepseek.com"
              disabled={saving || offline}
            />
          </label>
          {/^http:\/\//i.test(baseUrl.trim()) && (
              <small role="alert">HTTP 会明文传输访问码和试题，仅限本机或可信私网 IP。公网请用 HTTPS。</small>
            )}
            <label>
              模型名称
            <input
              list="paper-ai-models"
              value={modelInput}
              onChange={(e) => setModelInput(e.target.value)}
              placeholder="如 deepseek-v4-flash"
              disabled={saving || offline}
            />
            <datalist id="paper-ai-models">
              {(activePreset?.models || []).map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </datalist>
          </label>
          <div className="connectKeyField">
            <label htmlFor="paper-ai-key">服务商提供的访问码</label>
            <input
              id="paper-ai-key"
              type="password"
              value={apiKey}
              autoComplete="off"
              aria-describedby={model && (source || maskedKey) ? "paper-ai-key-meta" : undefined}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={model ? "同一服务地址可留空沿用" : "粘贴服务商提供的访问码"}
              disabled={saving || offline}
            />
            {model && (source || maskedKey) && (
              <small id="paper-ai-key-meta" className="connectKeyMeta">
                当前：{source || "已配置"}{maskedKey ? ` · ${maskedKey}` : ""}
              </small>
            )}
          </div>
        </div>
        <div className="connectActions">
          <button type="button" className="stamp connectSave" disabled={saving || offline} onClick={() => void saveConfig()}>
            {saving ? "保存中…" : "保存设置"}
          </button>
          <button type="button" disabled={waiting || offline} onClick={() => void setup()}>
            {waiting ? "请在 Windows 窗口完成设置…" : "本机窗口设置"}
          </button>
          {hasOwnKey && (
            <button type="button" disabled={saving || offline} onClick={() => void resetToTutoros()}>
              清除已保存访问码
            </button>
          )}
          <button type="button" onClick={() => void check()}>重新检测</button>
        </div>
        {notice && <p role="status" className="connectOk">{notice}</p>}
        {error && <p role="alert" className="connectErr">{error}</p>}
      </dialog>
    </div>
  )
  return { model, source, panel, openSettings }
}
