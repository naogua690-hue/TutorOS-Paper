export type Status = "running" | "cancelling" | "cancelled" | "partial" | "failed" | "success";
export interface Job<T, R> {
  plan: T[];
  results: R[];
  status: Status;
  error?: string;
}
export function createJob<T,R>(plan:T[]):Job<T,R> {
  if (!plan.length) throw Error("请先确定教学单元。");
  return {plan:structuredClone(plan), results:[], status:"running"};
}
