import { isBackdropClick } from "./dialogBackdrop"
import { useCallback, useEffect, useRef, useState } from "react"
import type { PaperDocument } from "../../../contracts/types"
import { buildRegionQueryPrompt } from "../../../packages/paper-core/src/prompt"
import { SUBJECT_OPTIONS, getSubjectLabel } from "../constants"

export interface RegionSpecItem {
  id: string
  name: string
  region: string
  subject_id: string
  grade: string
  spec_text: string
  updated_at: string
}

interface Props {
  open: boolean
  offline: boolean
  defaultRegion: string
  defaultSubjectId: string
  defaultGrade: string
  currentDoc?: PaperDocument
  onClose: () => void
  onChanged: () => void
}

export function RegionSpecDialog({
  open,
  offline,
  defaultRegion,
  defaultSubjectId,
  defaultGrade,
  currentDoc,
  onClose,
  onChanged,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [specs, setSpecs] = useState<RegionSpecItem[]>([])
  const [editingId, setEditingId] = useState<string | null>(null)
  const [name, setName] = useState("")
  const [region, setRegion] = useState(defaultRegion)
  const [subjectId, setSubjectId] = useState(defaultSubjectId === "general" ? "english" : defaultSubjectId)
  const [grade, setGrade] = useState(defaultGrade)
  const [specText, setSpecText] = useState("")
  const [sampleRaw, setSampleRaw] = useState("")
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState("")
  const [error, setError] = useState("")

  const loadList = useCallback(async (autoSelect?: { region: string; subjectId: string; grade: string }) => {
    if (offline) return
    try {
      const r = await fetch("/api/region-specs", { cache: "no-store" })
      if (!r.ok) return
      const data = await r.json()
      const list: RegionSpecItem[] = Array.isArray(data.specs) ? data.specs : []
      setSpecs(list)
      if (autoSelect && list.length > 0) {
        const reg = autoSelect.region.trim()
        const exact = list.find(
          (item) =>
            reg &&
            (item.region === reg || reg.includes(item.region) || item.region.includes(reg)) &&
            item.subject_id === autoSelect.subjectId &&
            (!autoSelect.grade || !item.grade || item.grade === autoSelect.grade)
        )
        if (exact) {
          setEditingId(exact.id)
          setName(exact.name)
          setRegion(exact.region)
          setSubjectId(exact.subject_id)
          setGrade(exact.grade)
          setSpecText(exact.spec_text)
        }
      }
    } catch {
      // Quietly handle unavailable server
    }
  }, [offline])

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open) {
      const nextSubj = defaultSubjectId && defaultSubjectId !== "general" ? defaultSubjectId : "english"
      setRegion(defaultRegion)
      setSubjectId(nextSubj)
      setGrade(defaultGrade)
      setEditingId(null)
      setName("")
      setSpecText("")
      setSampleRaw("")
      setFeedback("")
      setError("")
      void loadList({ region: defaultRegion, subjectId: nextSubj, grade: defaultGrade })
      if (!dlg.open) dlg.showModal()
    } else if (dlg.open) {
      dlg.close()
    }
  }, [open, defaultRegion, defaultSubjectId, defaultGrade, loadList])

  const queryPrompt = buildRegionQueryPrompt(region, getSubjectLabel(subjectId), grade)

  async function copyQueryPrompt() {
    try {
      await navigator.clipboard.writeText(queryPrompt)
      setFeedback("已复制查纲提示词，发给任意联网 AI 后把 5～8 行结果贴回下方即可。")
      setError("")
    } catch {
      setError("未能自动复制，请手动选中下方提示词复制。")
    }
  }

  async function extractFromCurrentDoc() {
    if (!currentDoc || offline) return
    setBusy(true)
    setError("")
    setFeedback("")
    try {
      const r = await fetch("/api/region-specs/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document: currentDoc }),
      })
      const data = await r.json()
      if (!r.ok) throw Error(data.detail || "提炼失败")
      setSpecText(data.spec_text || "")
      if (!name.trim()) setName(`${region.trim() || "当地"}${grade}${getSubjectLabel(subjectId)}模板`)
      setFeedback("已按当前试卷结构提炼 5～8 行规格，可微调后保存。")
    } catch (e) {
      setError(e instanceof Error ? e.message : "提炼失败")
    } finally {
      setBusy(false)
    }
  }

  async function extractFromRaw() {
    if (!sampleRaw.trim() || offline) return
    setBusy(true)
    setError("")
    setFeedback("")
    try {
      const r = await fetch("/api/region-specs/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ raw_text: sampleRaw, subject_id: subjectId }),
      })
      const data = await r.json()
      if (!r.ok) throw Error(data.detail || "提炼失败")
      setSpecText(data.spec_text || "")
      setFeedback("已从真题文字提炼规格摘要，可微调后保存。")
    } catch (e) {
      setError(e instanceof Error ? e.message : "提炼失败")
    } finally {
      setBusy(false)
    }
  }

  async function saveSpec() {
    if (offline) {
      setError("离线模式下暂不支持保存到本机模板。")
      return
    }
    setBusy(true)
    setError("")
    setFeedback("")
    try {
      const url = editingId ? `/api/region-specs/${encodeURIComponent(editingId)}` : "/api/region-specs"
      const method = editingId ? "PUT" : "POST"
      const r = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          region: region.trim(),
          subject_id: subjectId,
          grade: grade.trim(),
          spec_text: specText.trim(),
        }),
      })
      const data = await r.json()
      if (!r.ok) throw Error(data.detail || "保存失败")
      setFeedback(editingId ? "已更新地区模板。" : "已保存为本机地区模板。")
      setEditingId(data.spec?.id ?? null)
      await loadList()
      onChanged()
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败")
    } finally {
      setBusy(false)
    }
  }

  async function removeSpec(id: string) {
    if (offline) return
    setBusy(true)
    setError("")
    try {
      const r = await fetch(`/api/region-specs/${encodeURIComponent(id)}`, { method: "DELETE" })
      if (!r.ok) throw Error("删除失败")
      if (editingId === id) {
        setEditingId(null)
        setName("")
        setSpecText("")
      }
      await loadList()
      onChanged()
      setFeedback("已删除该模板。")
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="methodDesk regionDialog"
      aria-label="地区模板"
      onClose={onClose}
      onClick={(e) => { if (isBackdropClick(e)) onClose() }}
    >
      <header>
        <strong>地区模板</strong>
        <button type="button" className="dialogClose" aria-label="关闭地区模板" title="关闭（Esc）" onClick={onClose}>×</button>
      </header>
      <p className="regionLead">模板保存在本机。选中相同地区和学科时，出题会自动参考你填写的卷面要求。</p>

      <div className="regionQuickBar">
        <button type="button" className="btn btn-sm" onClick={() => void copyQueryPrompt()}>
          查当地考纲（复制提问词）
        </button>
        {currentDoc && (
          <button type="button" className="btn btn-sm" disabled={busy || offline} onClick={() => void extractFromCurrentDoc()}>
            提炼当前试卷
          </button>
        )}
      </div>

      <details className="regionSubBox">
        <summary>从真题文字提炼</summary>
        <textarea
          rows={2}
          value={sampleRaw}
          onChange={(e) => setSampleRaw(e.target.value)}
          placeholder="粘贴当地真题或试卷大题结构，点下方提炼…"
        />
        <button type="button" className="btn btn-sm" disabled={busy || offline || !sampleRaw.trim()} onClick={() => void extractFromRaw()}>
          提炼为 5～8 行规格
        </button>
      </details>

      <div className="regionForm">
        <div className="regionGrid">
          <label>
            地区
            <input value={region} onChange={(e) => setRegion(e.target.value)} placeholder="选择或输入省市" />
          </label>
          <label>
            学科
            <select value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
              {SUBJECT_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </label>
          <label>
            年级（留空通用）
            <input value={grade} onChange={(e) => setGrade(e.target.value)} placeholder="如 八年级 / 高一" />
          </label>
        </div>
        <div className="regionMetaRow">
          <label>
            模板名称
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="如 当地八年级英语常规卷" />
          </label>
        </div>
        <label>
          卷面规格（5～8 行纯文本）
          <textarea
            rows={4}
            value={specText}
            onChange={(e) => setSpecText(e.target.value)}
            placeholder={"示例：\n1. 选择/完形：...\n2. 阅读理解：...\n3. 语法填空：...\n4. 写作：..."}
          />
        </label>
        <div className="connectActions">
          <button
            type="button"
            className="stamp connectSave"
            disabled={busy || offline || !region.trim() || !specText.trim()}
            onClick={() => void saveSpec()}
          >
            {editingId ? "更新模板" : "保存模板"}
          </button>
          {editingId && (
            <button type="button" className="btn btn-sm" onClick={() => { setEditingId(null); setName(""); setSpecText("") }}>
              新建另一张
            </button>
          )}
        </div>
      </div>

      {feedback && <p role="status" className="connectOk">{feedback}</p>}
      {error && <p role="alert" className="connectErr">{error}</p>}

      {specs.length > 0 && (
        <div className="regionList">
          <div className="regionListHead">
            <strong>已保存的模板（{specs.length}）</strong>
            <span className="muted">点「编辑」即可载入上方修改</span>
          </div>
          {specs.map((item) => (
            <div key={item.id} className={`methodRow regionItem${editingId === item.id ? " is-editing" : ""}`}>
              <div>
                <strong>{item.name}</strong>
                <small>
                  {item.region} · {getSubjectLabel(item.subject_id)}{item.grade ? ` · ${item.grade}` : " · 通用年级"}
                </small>
              </div>
              <div className="regionItemActions">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setEditingId(item.id)
                    setName(item.name)
                    setRegion(item.region)
                    setSubjectId(item.subject_id)
                    setGrade(item.grade)
                    setSpecText(item.spec_text)
                    setFeedback("")
                    setError("")
                  }}
                >
                  编辑
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  disabled={busy}
                  onClick={() => void removeSpec(item.id)}
                >
                  删除
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </dialog>
  )
}
