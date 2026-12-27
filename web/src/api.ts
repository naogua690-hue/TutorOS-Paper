import type {
  Audience,
  CheckIssue,
  ExportConfirmationRequiredError,
  ExportFormat,
  PaperDocument,
  PaperListItem,
  PaperResponse,
  ParseResponse,
  PreflightResult,
  PrintProfile,
  ProfileMismatchError,
  RevisionConflictError,
  RevisionInfo,
  ZeroPrintableQuestionsError,
} from "../../contracts/types";

export interface UnreadyP0Item {
  scope?: "paper" | "question";
  question_id: string;
  question_no?: number | null;
  code: "missing_diagram" | "missing_table" | "option_conflict" | string;
  raw_code?: string;
  group_id?: string | null;
  message: string;
}

export class ApiError extends Error {
  status: number;
  error_code?: string;
  current?: PaperDocument;
  preflight?: PreflightResult;
  unready_items?: UnreadyP0Item[];
  unready_question_ids?: string[];
  unready_question_nos?: number[];
  detail?: unknown;

  constructor(
    status: number,
    message: string,
    opts?: {
      error_code?: string;
      current?: PaperDocument;
      preflight?: PreflightResult;
      unready_items?: UnreadyP0Item[];
      unready_question_ids?: string[];
      unready_question_nos?: number[];
      detail?: unknown;
    }
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.error_code = opts?.error_code;
    this.current = opts?.current;
    this.preflight = opts?.preflight;
    this.unready_items = opts?.unready_items;
    this.unready_question_ids = opts?.unready_question_ids;
    this.unready_question_nos = opts?.unready_question_nos;
    this.detail = opts?.detail;
  }
}

async function parseErrorResponse(res: Response): Promise<never> {
  let data: Record<string, unknown> | null = null;
  try {
    data = (await res.json()) as Record<string, unknown>;
  } catch {
    throw new ApiError(res.status, (res.status === 409 ? "试卷已在别处更新，请重新打开。" : "暂时无法完成操作，请稍后再试。"));
  }

  const code = typeof data.error_code === "string" ? data.error_code : undefined;
  if (code === "revision_conflict" || code === "profile_mismatch") {
    const typed = data as unknown as RevisionConflictError | ProfileMismatchError;
    throw new ApiError(res.status, typed.message || "版本冲突", {
      error_code: typed.error_code,
      current: typed.current,
      detail: data,
    });
  }
  if (code === "unready_questions_blocked") {
    throw new ApiError(res.status, typeof data.message === "string" ? data.message : "存在 P0 未就绪题，已阻断导出", {
      error_code: code,
      preflight: data.preflight as PreflightResult | undefined,
      unready_items: Array.isArray(data.unready_items) ? (data.unready_items as UnreadyP0Item[]) : undefined,
      unready_question_ids: Array.isArray(data.unready_question_ids)
        ? (data.unready_question_ids as string[])
        : undefined,
      unready_question_nos: Array.isArray(data.unready_question_nos)
        ? (data.unready_question_nos as number[])
        : undefined,
      detail: data,
    });
  }
  if (code === "export_confirmation_required" || code === "zero_printable_questions") {
    const typed = data as unknown as ExportConfirmationRequiredError | ZeroPrintableQuestionsError;
    throw new ApiError(res.status, typed.message || "导出预检未通过", {
      error_code: typed.error_code,
      preflight: typed.preflight,
      detail: data,
    });
  }

  const detail = data.detail;
  const msg =
    typeof data.message === "string"
      ? data.message
      : typeof detail === "string"
        ? detail
        : detail && typeof detail === "object" && "message" in detail && typeof (detail as { message: unknown }).message === "string"
          ? (detail as { message: string }).message
          : (res.status === 409 ? "试卷已在别处更新，请重新打开。" : "暂时无法完成操作，请稍后再试。");

  throw new ApiError(res.status, msg, { error_code: code, detail: data });
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  return (await res.json()) as T;
}

export function requestRepair(prompt: string, fields: string[], signal: AbortSignal) {
  return requestJson<{patch: unknown}>("/api/ai/repair", {
    method: "POST", headers: {"X-Paper-Action":"repair"},
    body: JSON.stringify({prompt, fields}),
    signal: AbortSignal.any([signal, AbortSignal.timeout(180000)]),
  });
}

export function checkRepairDraft(doc: PaperDocument, signal: AbortSignal) {
  return requestJson<{issues: CheckIssue[]; unready_items: UnreadyP0Item[]}>("/api/repair/check", {
    method: "POST", body: JSON.stringify(doc), signal,
  });
}

export async function parseText(params: {
  raw_source: string;
  subject_id: string;
  entry?: "paste" | "clipboard" | "api" | "manual";
  preset?: "a4_1" | "b4_2";
  show_binding_line?: boolean;
}): Promise<ParseResponse> {
  return requestJson<ParseResponse>("/api/parse", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function listPapers(): Promise<PaperListItem[]> {
  const data = await requestJson<{ papers: PaperListItem[] }>("/api/papers");
  return data.papers;
}

export async function createPaper(document: PaperDocument): Promise<PaperResponse> {
  return requestJson<PaperResponse>("/api/papers", {
    method: "POST",
    body: JSON.stringify({ document }),
  });
}

export async function getPaper(paperId: string): Promise<PaperResponse> {
  return requestJson<PaperResponse>(`/api/papers/${encodeURIComponent(paperId)}`);
}

export async function updatePaper(
  paperId: string,
  document: PaperDocument,
  expectedRevision: number,
  expectedDigest: string
): Promise<PaperResponse> {
  return requestJson<PaperResponse>(`/api/papers/${encodeURIComponent(paperId)}`, {
    method: "PUT",
    body: JSON.stringify({
      document,
      expected_revision: expectedRevision,
      expected_digest: expectedDigest,
    }),
  });
}

export async function listRevisions(paperId: string): Promise<RevisionInfo[]> {
  const data = await requestJson<{ revisions: RevisionInfo[] }>(
    `/api/papers/${encodeURIComponent(paperId)}/revisions`
  );
  return data.revisions;
}

export async function restoreRevision(
  paperId: string,
  params: {
    target_revision: number;
    target_digest: string;
    expected_revision: number;
    expected_digest: string;
  }
): Promise<PaperResponse> {
  return requestJson<PaperResponse>(`/api/papers/${encodeURIComponent(paperId)}/restore`, {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function uploadAsset(file: File): Promise<{ asset_id: string; size: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/assets", {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  return (await res.json()) as { asset_id: string; size: number };
}

export async function renderDiagram(params: {
  spec: unknown;
  alt?: string;
  stem?: string;
  answers?: string[];
  sanitize?: boolean;
}): Promise<{ asset_id: string; alt: string; size: number }> {
  return requestJson<{ asset_id: string; alt: string; size: number }>("/api/diagrams/render", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function preflightPaper(
  paperId: string,
  revision: number,
  versionDigest: string
): Promise<PreflightResult & {unready_items: UnreadyP0Item[]}> {
  return requestJson<PreflightResult & {unready_items: UnreadyP0Item[]}>(`/api/papers/${encodeURIComponent(paperId)}/preflight`, {
    method: "POST",
    body: JSON.stringify({ revision, version_digest: versionDigest }),
  });
}

export async function previewPaperPdf(
  paperId: string,
  params: {
    revision: number;
    version_digest: string;
    audience: Audience;
    print_profile: PrintProfile;
    compact?: boolean;
  },
  signal?: AbortSignal
): Promise<Blob> {
  const res = await fetch(`/api/papers/${encodeURIComponent(paperId)}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
    signal,
  });
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  return res.blob();
}

export async function exportPaper(
  paperId: string,
  params: {
    revision: number;
    version_digest: string;
    audience: Audience;
    print_profile: PrintProfile;
    format: ExportFormat;
    skip_invalid?: boolean;
    allow_unready?: boolean;
    acknowledged_unready?: UnreadyP0Item[];
    compact?: boolean;
  },
  signal?: AbortSignal
): Promise<{ blob: Blob; filename: string; warnings: string[] }> {
  const res = await fetch(`/api/papers/${encodeURIComponent(paperId)}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
    signal,
  });
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename\*=UTF-8''([^;]+)/i);
  const filename = match ? decodeURIComponent(match[1]) : `paper.${params.format === "word" ? "docx" : "pdf"}`;
  let warnings: string[] = [];
  const rawWarnings = res.headers.get("X-Paper-Warnings");
  if (rawWarnings) {
    try {
      const parsed = JSON.parse(decodeURIComponent(rawWarnings));
      if (Array.isArray(parsed)) warnings = parsed.filter((item): item is string => typeof item === "string");
    } catch {
      // ignore malformed warning header
    }
  }
  const blob = await res.blob();
  return { blob, filename, warnings };
}

export async function exportPaperBundle(paperId: string): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`/api/papers/${encodeURIComponent(paperId)}/bundle`);
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename\*=UTF-8''([^;]+)/i);
  const filename = match ? decodeURIComponent(match[1]) : `${paperId}.paper.zip`;
  const blob = await res.blob();
  return { blob, filename };
}

export async function importPaperBundle(file: File): Promise<{ document: PaperDocument; checks: CheckIssue[] }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/papers/import-bundle", {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    return parseErrorResponse(res);
  }
  return (await res.json()) as { document: PaperDocument; checks: CheckIssue[] };
}
