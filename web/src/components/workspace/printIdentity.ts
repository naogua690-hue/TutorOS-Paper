import type { Audience, PaperDocument } from "../../../../contracts/types";

export interface P0BlockItem {
  paper?: boolean;
  questionId: string;
  questionNo: number | null;
  code: string;
  message: string;
}

export function previewIdentity(target: PaperDocument, audience: Audience, compact: boolean) {
  const { id, revision, version_digest, print_profile } = target.meta;
  return JSON.stringify([id, revision, version_digest, print_profile, audience, compact]);
}
