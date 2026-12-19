import { Capacitor } from "@capacitor/core";

export type RuntimeMode = "desktop" | "offline";

export async function detectRuntimeMode(timeoutMs = 1200): Promise<RuntimeMode> {
  if (Capacitor.isNativePlatform()) {
    return "offline";
  }
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch("/api/health", {
      method: "GET",
      signal: controller.signal,
      cache: "no-store",
    });
    if (!resp.ok) {
      return "offline";
    }
    const contentType = resp.headers.get("content-type") || "";
    if (!contentType.includes("application/json")) {
      return "offline";
    }
    return "desktop";
  } catch {
    return "offline";
  } finally {
    window.clearTimeout(timer);
  }
}
