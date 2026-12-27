import { useEffect, useRef, useState } from "react";
import { computeNumbering } from "../../../../packages/paper-core/src/numbering";
import type { CheckIssue, MediaItem, PaperDocument, PaperSection, Question, QuestionGroup } from "../../../../contracts/types";
import { renderDiagram } from "../../api";
import { emptyLayer,encodeLayer } from "../../../../packages/paper-core/src/overlay";
import { storeImage } from "./storeImage";
import { DIAGRAM_PRESETS } from "../../constants";
import * as edit from "../../../../packages/paper-core/src/document";

export interface EditorProps {
  doc: PaperDocument;
  issues: CheckIssue[];
  highlightedId: string | null;
  onHighlight: (id: string) => void;
  onDelete: (doc: PaperDocument, number: number) => void;
  numbering: ReturnType<typeof computeNumbering>;
  onChange: (next: PaperDocument, checks?: CheckIssue[]) => void;
  onVariant?:(source:string)=>void;
  showKeys?:boolean;
  offlineMode?: boolean;
}

export function useEditor({
  doc,
  issues,
  highlightedId,
  onHighlight,
  numbering,
  onDelete,
  onChange,
  onVariant,showKeys,
  offlineMode = false,
}: EditorProps) {
  const [showSources, setShowSources] = useState(false);
  const [diagramTargetQid, setDiagramTargetQid] = useState<string | null>(null);
  const [diagramSpecText, setDiagramSpecText] = useState(DIAGRAM_PRESETS[0].spec);
  const [diagramError, setDiagramError] = useState<string | null>(null);
  const [uploadingId, setUploadingId] = useState<string | null>(null);
  const [expandedGroupExtras, setExpandedGroupExtras] = useState<Record<string, boolean>>({});


  const [active, setActive] = useState<string | null>(null);
  const pointerDown = useRef(false);
  const [material, setMaterial] = useState<string | null>(null);
  const [targets, setTargets] = useState<Record<number, string>>({});
  const latest = useRef({ doc, onChange });
  latest.current = { doc, onChange };
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (!active) return;
    if (!document.getElementById(`entity-${active}`)) {
      setActive(null);
      return;
    }
    function closeOutside(event: Event) {
      if (!event.composedPath().some(node => node instanceof HTMLElement && node.classList.contains("question-block"))) {
        setActive(current => current === active ? null : current);
      }
    }
    // Wait for click to avoid moving another question out from under the pointer.
    function startPointer() { pointerDown.current = true; }
    function endPointer() { pointerDown.current = false; }
    document.addEventListener("pointerdown", startPointer, true);
    document.addEventListener("pointerup", endPointer, true);
    document.addEventListener("pointercancel", endPointer, true);
    document.addEventListener("click", closeOutside, true);
    return () => {
      endPointer();
      document.removeEventListener("pointerdown", startPointer, true);
      document.removeEventListener("pointerup", endPointer, true);
      document.removeEventListener("pointercancel", endPointer, true);
      document.removeEventListener("click", closeOutside, true);
    };
  }, [active, doc.sections]);

  const destinations = doc.sections.flatMap((sec, i) => sec.groups.map((grp, j) => ({
    sec, grp, label: `${numbering.sections[i].displayHeading} · 题组 ${j + 1}`,
  })));

  function jumpToEntity(issue: CheckIssue) {
    if (issue.code === "unparsed_block") {
      const idx = issues.filter(item => item.code === "unparsed_block").indexOf(issue);
      onHighlight(`unparsed-${idx}`);
      return;
    }
    let targetId = issue.entity_id || issue.group_id;
    if (targetId && !document.getElementById(`entity-${targetId}`)) {
      for (const sec of doc.sections) {
        for (const grp of sec.groups) {
          for (const q of grp.questions) {
            if (q.subparts.some((sp) => sp.id === targetId)) {
              targetId = q.id;
              break;
            }
          }
        }
      }
      if (!document.getElementById(`entity-${targetId}`) && issue.group_id) {
        targetId = issue.group_id;
      }
    }
    if (!targetId) return;
    onHighlight(targetId);
  }

  function updateSection(i: number, change: (s: PaperSection) => PaperSection) {
    const sec = doc.sections[i];
    onChange(edit.updateSection(doc, sec.id, change(sec)));
  }

  // Uploads may complete after another edit or reorder. Resolve by stable ID.
  function updateGroup(i: number, j: number, change: (g: QuestionGroup) => QuestionGroup) {
    const sec = doc.sections[i];
    const id = sec.groups[j].id;
    const current = latest.current;
    const group = current.doc.sections.find(s => s.id === sec.id)?.groups.find(g => g.id === id);
    if (mounted.current && group) current.onChange(edit.updateGroup(current.doc, sec.id, id, change(group)));
  }

  function updateQuestion(i: number, j: number, k: number, change: (q: Question) => Question) {
    const sec = doc.sections[i];
    const grp = sec.groups[j];
    const id = grp.questions[k].id;
    const current = latest.current;
    const question = current.doc.sections.find(s => s.id === sec.id)?.groups
      .find(g => g.id === grp.id)?.questions.find(q => q.id === id);
    if (mounted.current && question) current.onChange(edit.updateQuestion(current.doc, sec.id, grp.id, id, change(question)));
  }

  async function handleImageUpload(
    file: File,
    onAddMedia: (item: MediaItem) => void,
    entityId: string
  ) {
    setUploadingId(entityId);
    try {
      const asset_id=await storeImage(file,offlineMode);
      onAddMedia({type:"image",asset_id,alt:file.name||"题图"});
    } catch (err) {
      alert(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploadingId(null);
    }
  }

  async function handleRenderDiagram(
    q: Question,
    sIdx: number,
    gIdx: number,
    qIdx: number
  ) {
    if (offlineMode) {
      setDiagramError("离线模式暂不支持绘制题图，请使用「上传题图」。");
      return;
    }
    setDiagramError(null);
    try {
      const spec = JSON.parse(diagramSpecText);
      const res = await renderDiagram({
        spec,
        alt: "题图",
        stem: q.stem,
        answers: q.answers,
        sanitize: true,
      });
      if (JSON.stringify(latest.current.doc)!==JSON.stringify(doc)) throw Error("试卷已变化，请核对题干后重绘。");
      const layer=emptyLayer(res.asset_id);
      layer.facts=JSON.stringify(spec);
      updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
        ...cur,
        media: [...cur.media, { type: "image", asset_id: res.asset_id, alt: encodeLayer(res.alt,layer) }],
      }));
      setDiagramTargetQid(null);
    } catch (err) {
      setDiagramError(err instanceof SyntaxError ? "绘图内容有误，请重新选择示例并检查填写的数字。" : err instanceof Error ? err.message : "绘图失败");
    }
  }

  return {
    active, destinations, diagramError, diagramSpecText, diagramTargetQid, doc, expandedGroupExtras,
    handleImageUpload, handleRenderDiagram, highlightedId, issues, jumpToEntity, material,
    numbering, offlineMode, onChange, onDelete, onHighlight, onVariant, pointerDown, setActive,
    setDiagramError, setDiagramSpecText, setDiagramTargetQid, setExpandedGroupExtras, setMaterial,
    setShowSources, setTargets, showKeys, showSources, targets, updateGroup, updateQuestion,
    updateSection, uploadingId,
  };
}

export type EditorState = ReturnType<typeof useEditor>;
