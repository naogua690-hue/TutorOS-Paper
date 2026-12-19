import { snapshotToTypstSource } from "../../packages/paper-core/src/typst";
import type { FilteredPaperSnapshot } from "../../packages/paper-core/src/types";
import { saveOrShareFile } from "./nativeExport";

export async function exportTypstSourceFile(
  snapshot: FilteredPaperSnapshot,
  filename: string
): Promise<void> {
  const typSource = snapshotToTypstSource(snapshot);
  const bytes = new TextEncoder().encode(typSource);
  await saveOrShareFile(filename, bytes, "text/plain;charset=utf-8");
}

export function triggerOfflinePrintPdf(onBeforePrint?: () => void): void {
  onBeforePrint?.();
  if (typeof window.requestAnimationFrame === "function") {
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        window.print();
      });
    });
  } else {
    window.print();
  }
}
