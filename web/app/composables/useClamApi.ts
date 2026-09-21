import type {
  JobInfo,
  LogsResponse,
  QuarantineListResponse,
  StatusResponse,
} from "~/types/api"

export function useClamApi() {
  const config = useRuntimeConfig()
  const base = computed(() => String(config.public.apiBase).replace(/\/$/, ""))

  async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers = new Headers(options.headers)
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json")
    }
    const res = await fetch(`${base.value}${path}`, {
      ...options,
      headers,
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) {
      const message =
        typeof data?.error === "string" ? data.error : `Request failed (${res.status})`
      throw new Error(message)
    }
    return data as T
  }

  return {
    getStatus: () => api<StatusResponse>("/status"),
    getJobs: () => api<{ jobs: JobInfo[] }>("/jobs"),
    getLogs: (limit = 500) => api<LogsResponse>(`/logs?limit=${limit}`),
    getQuarantine: () => api<QuarantineListResponse>("/quarantine"),
    queueScan: (path: string) =>
      api<{ status: string; id: string; path: string }>("/scan", {
        method: "POST",
        body: JSON.stringify({ path }),
      }),
    queueFreshclam: () =>
      api<{ status: string; id: string }>("/freshclam", { method: "POST" }),
    deleteQuarantine: (name: string) =>
      api<{ status: string; name: string }>(`/quarantine/${encodeURIComponent(name)}`, {
        method: "DELETE",
      }),
    restoreQuarantine: (name: string, path: string) =>
      api<{ status: string; name: string; path: string }>(
        `/quarantine/${encodeURIComponent(name)}/restore`,
        {
          method: "POST",
          body: JSON.stringify({ path }),
        },
      ),
  }
}
