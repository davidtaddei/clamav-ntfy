export type ScanStatus = "ok" | "infected" | "error" | "running" | "queued"

export interface InfectedFile {
  path: string
  signature: string
}

export interface JobInfo {
  id: string
  path: string | null
  source: string
  kind: "scan" | "freshclam"
  queued_at: string | null
  started_at: string | null
  finished_at: string | null
  ok: boolean | null
  scan_status: ScanStatus | null
  infected_count: number | null
  scanned_count: number | null
  infected_files: InfectedFile[]
  message: string | null
}

export interface StatusResponse {
  scanning: boolean
  current_job: JobInfo | null
  queue_length: number
  last_job: JobInfo | null
  next_periodic_at: string | null
  scan_path: string
  scan_root: string
  scan_interval: number
  quarantine_enabled: boolean
  quarantine_path: string | null
  freshclam_enabled: boolean
}

export interface QuarantineFile {
  name: string
  size: number
  modified_at: string
}

export interface QuarantineListResponse {
  enabled: boolean
  path: string | null
  files: QuarantineFile[]
}

export interface LogEntry {
  ts: string
  line: string
  job_id: string | null
}

export interface LogsResponse {
  limit: number
  entries: LogEntry[]
}
