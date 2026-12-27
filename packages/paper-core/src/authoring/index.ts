import { renderApiPrompt } from "./adapters/api.ts";
import { renderExternalPrompt } from "./adapters/external.ts";
import { compilePaperSpec } from "./compileSpec.ts";
import { resolveMethods } from "./resolveMethods.ts";
import { computeTaskTier } from "./tier.ts";
import type { AuthoringInput, AuthoringPromptBundle } from "./types.ts";

export * from "./types.ts";
export * from "./compileSpec.ts";
export * from "./data/scopes/stages.ts";
export * from "./data/scopes/juniorHigh.ts";
export * from "./resolveBlueprint.ts";
export * from "./resolveMethods.ts";
export * from "./reconcile.ts";
export * from "./repair.ts";
export * from "./split.ts";
export * from "./tier.ts";
export * from "./uiHelpers.ts";
export * from "./adapters/external.ts";
export * from "./adapters/api.ts";

export function buildAuthoringBundle(input: AuthoringInput): AuthoringPromptBundle {
  const { spec, summary } = compilePaperSpec(input);
  const methods = resolveMethods(spec);
  const taskTier = computeTaskTier(spec, summary);
  const externalPrompt = renderExternalPrompt(spec, summary, methods);
  const apiPrompt = renderApiPrompt(spec, summary, methods);
  return {
    spec,
    summary,
    methods,
    taskTier,
    externalPrompt,
    apiPrompt,
  };
}

export * from "./answerPlan.ts";
