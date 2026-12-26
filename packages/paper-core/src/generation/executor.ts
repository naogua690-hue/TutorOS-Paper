import type { Job } from "./jobs.ts";

// Checkpoint before the next request. A provider can still finish an aborted call.
export async function execute<T,R>(
  job:Job<T,R>, run:(item:T,signal:AbortSignal)=>Promise<R>,
  notify:(snapshot:Job<T,R>)=>void, signal:AbortSignal
) {
  const emit = () => notify({...job,results:job.results.slice()});
  const cancel = () => { job.status="cancelling"; emit(); };
  signal.addEventListener("abort",cancel);
  try {
    job.status="running";
    delete job.error;
    emit();
    while (job.results.length < job.plan.length) {
      signal.throwIfAborted();
      const value=await run(job.plan[job.results.length],signal);
      signal.throwIfAborted();
      job.results.push(value);
      emit();
    }
    job.status="success";
  } catch (e) {
    job.status=signal.aborted?"cancelled":job.results.length?"partial":"failed";
    if (!signal.aborted) job.error=e instanceof Error?e.message:"生成中断";
  } finally {
    signal.removeEventListener("abort",cancel);
    emit();
  }
}

export async function requestUnit(prompt:string,subject_id:string,signal:AbortSignal):Promise<string> {
  const res=await fetch("/api/ai/generate",{
    method:"POST",signal:AbortSignal.any([signal,AbortSignal.timeout(300000)]),
    headers:{"Content-Type":"application/json","X-Paper-Action":"generate"},
    body:JSON.stringify({prompt,subject_id,authoring_v2:true,limits:{fragment:true}})
  });
  const data=await res.json();
  if (!res.ok || data.clarify || data.truncated || !data.text?.trim())
    throw Error(data.clarify || data.detail || "未收到完整试题，请检查要求后重试。");
  return data.text;
}
