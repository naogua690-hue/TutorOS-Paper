import { useEffect, useState } from "react";
import type { CheckIssue, PaperDocument } from "../../../../contracts/types";
import { createHistory } from "../../../../packages/paper-core/src/history";
import { computeNumbering } from "../../../../packages/paper-core/src/numbering";
import { createEmptyDraft, updateMeta } from "../../../../packages/paper-core/src/document";

export function usePaperHistory() {

  const [history, setHistory] = useState(() =>
    createHistory({ doc: createEmptyDraft("math"), issues: [] as CheckIssue[] })
  );
  const [clean, setClean] = useState(history.present.doc);
  const [isPersisted, setIsPersisted] = useState(false);
  const { doc: snapshot, issues } = history.present;
  const isDirty = clean !== snapshot;
  // Undo restores content only. Writes must always target the last server revision.
  const identity = (meta: PaperDocument["meta"]) => ({
    id: meta.id, revision: meta.revision, version_digest: meta.version_digest, updated_at: meta.updated_at,
  });
  const doc = isDirty ? updateMeta(snapshot, identity(clean.meta)) : snapshot;
  const numbering = computeNumbering(doc);
  const [recovery,setRecovery]=useState<PaperDocument|null>(()=>{
    try{return JSON.parse(sessionStorage.getItem("paper.recovery")||"null")}catch{return null}
  })
  // A reload never writes into the original saved paper. Recovery opens a fresh draft.
  useEffect(()=>{
    function stash(){
      if(!isDirty)return
      try{sessionStorage.setItem("paper.recovery",JSON.stringify(snapshot))}catch{/* leave the normal unsaved warning active */}
    }
    window.addEventListener("pagehide",stash)
    return ()=>window.removeEventListener("pagehide",stash)
  },[snapshot,isDirty])
  const [deleted, setDeleted] = useState<{doc: PaperDocument; number: number}>();
  useEffect(() => {
    if (!deleted) return;
    if (deleted.doc !== snapshot) { setDeleted(undefined); return; }
    const timer = window.setTimeout(() => setDeleted(undefined), 6500);
    return () => clearTimeout(timer);
  }, [deleted, snapshot]);
  // Warn before leaving page with unsaved changes
  useEffect(() => {
    function handleBeforeUnload(e: BeforeUnloadEvent) {
      if (isDirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  return {
    deleted, doc, history, identity, isDirty, isPersisted, issues, numbering, recovery, setClean,
    setDeleted, setHistory, setIsPersisted, setRecovery, snapshot,
  };
}
