<script setup lang="ts">
import type { QuarantineFile, JobInfo, LogEntry, StatusResponse } from "~/types/api"

const api = useClamApi()
const config = useRuntimeConfig()

const status = ref<StatusResponse | null>(null)
const jobs = ref<JobInfo[]>([])
const logEntries = ref<LogEntry[]>([])
const quarantine = ref<{
  enabled: boolean
  path: string | null
  files: QuarantineFile[]
} | null>(null)

const loading = ref(true)
const error = ref("")
const notice = ref("")
const scanPath = ref("")
const restorePath = ref("")
const restoringName = ref<string | null>(null)
const busy = ref<"scan" | "freshclam" | "delete" | "restore" | null>(null)

let timer: ReturnType<typeof setInterval> | null = null

function formatInterval(seconds: number) {
  if (seconds <= 0) return "off"
  if (seconds >= 86400 && seconds % 86400 === 0) return `${seconds / 86400}d`
  if (seconds >= 3600 && seconds % 3600 === 0) return `${seconds / 3600}h`
  if (seconds >= 60 && seconds % 60 === 0) return `${seconds / 60}m`
  return `${seconds}s`
}

function formatWhen(value: string | null) {
  if (!value) return "—"
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value))
  } catch {
    return value
  }
}

function formatBytes(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

async function refresh() {
  try {
    const [nextStatus, nextJobs, nextQuarantine, nextLogs] = await Promise.all([
      api.getStatus(),
      api.getJobs(),
      api.getQuarantine(),
      api.getLogs(500),
    ])
    status.value = nextStatus
    jobs.value = nextJobs.jobs
    quarantine.value = nextQuarantine
    logEntries.value = nextLogs.entries
    if (!scanPath.value && nextStatus.scan_path) {
      scanPath.value = nextStatus.scan_path
    }
    error.value = ""
  } catch (err) {
    error.value = err instanceof Error ? err.message : "Failed to load status"
  } finally {
    loading.value = false
  }
}

async function runScan() {
  if (!scanPath.value.trim()) {
    notice.value = "Enter a path under the scan root."
    return
  }
  busy.value = "scan"
  notice.value = ""
  try {
    const queued = await api.queueScan(scanPath.value.trim())
    notice.value = `Scan queued · ${queued.id.slice(0, 8)}`
    await refresh()
  } catch (err) {
    notice.value = err instanceof Error ? err.message : "Scan failed"
  } finally {
    busy.value = null
  }
}

async function runFreshclam() {
  busy.value = "freshclam"
  notice.value = ""
  try {
    const queued = await api.queueFreshclam()
    notice.value = `Database update queued · ${queued.id.slice(0, 8)}`
    await refresh()
  } catch (err) {
    notice.value = err instanceof Error ? err.message : "Update failed"
  } finally {
    busy.value = null
  }
}

async function removeQuarantine(name: string) {
  if (!confirm(`Permanently delete quarantined file "${name}"?`)) return
  busy.value = "delete"
  notice.value = ""
  try {
    await api.deleteQuarantine(name)
    notice.value = `Deleted ${name}`
    await refresh()
  } catch (err) {
    notice.value = err instanceof Error ? err.message : "Delete failed"
  } finally {
    busy.value = null
  }
}

function beginRestore(name: string) {
  restoringName.value = name
  const root = status.value?.scan_root || ""
  restorePath.value = root ? `${root.replace(/\/$/, "")}/${name}` : name
}

async function confirmRestore() {
  if (!restoringName.value || !restorePath.value.trim()) return
  busy.value = "restore"
  notice.value = ""
  try {
    const restored = await api.restoreQuarantine(
      restoringName.value,
      restorePath.value.trim(),
    )
    notice.value = `Restored to ${restored.path}`
    restoringName.value = null
    await refresh()
  } catch (err) {
    notice.value = err instanceof Error ? err.message : "Restore failed"
  } finally {
    busy.value = null
  }
}

onMounted(async () => {
  await refresh()
  timer = setInterval(refresh, Number(config.public.pollMs) || 2500)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="shell">
    <header class="hero rise">
      <div class="hero__scan" aria-hidden="true" />
      <p class="eyebrow">operations console</p>
      <h1>clamav-ntfy</h1>
      <p class="lede">
        Watch live status, launch scans, refresh the virus DB, and manage quarantined
        files — all from one surface.
      </p>
      <div class="hero__cta">
        <ActionButton
          :loading="busy === 'freshclam'"
          :disabled="!!busy"
          @click="runFreshclam"
        >
          Update database
        </ActionButton>
        <ActionButton variant="ghost" :disabled="!!busy" @click="refresh">
          Refresh now
        </ActionButton>
      </div>
    </header>

    <p v-if="error" class="banner banner--error rise">{{ error }}</p>
    <p v-else-if="notice" class="banner rise">{{ notice }}</p>

    <section class="stats rise rise-delay-1">
      <StatusPill
        label="Engine"
        :value="status?.scanning ? 'scanning' : loading ? '…' : 'idle'"
        :tone="status?.scanning ? 'live' : 'ok'"
      />
      <StatusPill label="Queue" :value="status ? String(status.queue_length) : '—'" />
      <StatusPill
        label="Interval"
        :value="status ? formatInterval(status.scan_interval) : '—'"
      />
      <StatusPill
        label="Next periodic"
        :value="formatWhen(status?.next_periodic_at ?? null)"
      />
    </section>

    <div class="grid rise rise-delay-2">
      <PanelCard
        title="Run a scan"
        :subtitle="status ? `Root · ${status.scan_root}` : 'Queue an on-demand path scan'"
      >
        <form class="scan-form" @submit.prevent="runScan">
          <label>
            <span>Path</span>
            <input
              v-model="scanPath"
              type="text"
              placeholder="/scan/downloads"
              autocomplete="off"
              spellcheck="false"
            />
          </label>
          <div class="scan-form__row">
            <ActionButton type="submit" :loading="busy === 'scan'" :disabled="!!busy">
              Queue scan
            </ActionButton>
            <p class="hint">
              Skips freshclam. Infected files move to quarantine when enabled.
            </p>
          </div>
        </form>

        <div v-if="status?.current_job" class="current">
          <h3>In flight</h3>
          <JobResult :job="status.current_job" />
        </div>
      </PanelCard>

      <PanelCard title="Service" subtitle="Configured paths and last completed job">
        <dl class="kv">
          <div>
            <dt>Scan path</dt>
            <dd>{{ status?.scan_path || "—" }}</dd>
          </div>
          <div>
            <dt>Quarantine</dt>
            <dd>
              {{ status?.quarantine_enabled ? status.quarantine_path : "disabled" }}
            </dd>
          </div>
          <div>
            <dt>Last job</dt>
            <dd>
              <template v-if="status?.last_job">
                {{ status.last_job.kind }} ·
                {{ status.last_job.scan_status || (status.last_job.ok ? "ok" : "error") }}
              </template>
              <template v-else>—</template>
            </dd>
          </div>
        </dl>
      </PanelCard>
    </div>

    <div class="rise rise-delay-3 log-panel">
      <PanelCard
        title="Scan log"
        :subtitle="
          status?.scanning
            ? 'Live — last 500 lines from clamscan / freshclam'
            : 'Last 500 lines from clamscan / freshclam'
        "
      >
        <LogTail :entries="logEntries" :scanning="!!status?.scanning" />
      </PanelCard>
    </div>

    <div class="grid grid--wide rise rise-delay-3">
      <PanelCard
        title="Scan results"
        subtitle="Recent jobs kept in memory on the service"
      >
        <div v-if="!jobs.length" class="empty">
          No jobs yet. Queue a scan to populate history.
        </div>
        <div v-else class="job-list">
          <JobResult v-for="job in jobs" :key="job.id" :job="job" />
        </div>
      </PanelCard>

      <PanelCard
        title="Quarantine"
        :subtitle="
          quarantine?.enabled
            ? `Holding ${quarantine.files.length} file(s)`
            : 'Set QUARANTINE_PATH on the service to enable'
        "
      >
        <div v-if="!quarantine?.enabled" class="empty">
          Quarantine is off. Restart the API with
          <code>QUARANTINE_PATH=/quarantine</code>.
        </div>
        <div v-else-if="!quarantine.files.length" class="empty">
          No quarantined files. Clean so far.
        </div>
        <ul v-else class="q-list">
          <li v-for="file in quarantine.files" :key="file.name">
            <div>
              <strong>{{ file.name }}</strong>
              <span
                >{{ formatBytes(file.size) }} · {{ formatWhen(file.modified_at) }}</span
              >
            </div>
            <div class="q-actions">
              <ActionButton
                variant="ghost"
                :disabled="!!busy"
                @click="beginRestore(file.name)"
              >
                Restore
              </ActionButton>
              <ActionButton
                variant="danger"
                :disabled="!!busy"
                @click="removeQuarantine(file.name)"
              >
                Delete
              </ActionButton>
            </div>
          </li>
        </ul>

        <div v-if="restoringName" class="restore">
          <h3>Restore {{ restoringName }}</h3>
          <label>
            <span>Destination under scan root</span>
            <input v-model="restorePath" type="text" spellcheck="false" />
          </label>
          <div class="scan-form__row">
            <ActionButton
              :loading="busy === 'restore'"
              :disabled="!!busy"
              @click="confirmRestore"
            >
              Confirm restore
            </ActionButton>
            <ActionButton variant="ghost" @click="restoringName = null">
              Cancel
            </ActionButton>
          </div>
        </div>
      </PanelCard>
    </div>
  </div>
</template>

<style scoped>
.shell {
  width: min(1120px, calc(100% - 2rem));
  margin: 0 auto;
  padding: 2.5rem 0 4rem;
}

.hero {
  position: relative;
  overflow: hidden;
  padding: 2rem 1.6rem 1.8rem;
  border: 1px solid var(--line);
  border-radius: calc(var(--radius) + 4px);
  background:
    linear-gradient(135deg, rgba(184, 255, 60, 0.09), transparent 42%),
    rgba(10, 16, 14, 0.85);
  margin-bottom: 1.25rem;
}

.hero__scan {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(180deg, transparent, rgba(184, 255, 60, 0.08), transparent);
  height: 40%;
  animation: scanline 4.5s linear infinite;
  opacity: 0.55;
}

.eyebrow {
  position: relative;
  margin: 0 0 0.55rem;
  color: var(--acid);
  text-transform: uppercase;
  letter-spacing: 0.14em;
  font-size: 0.72rem;
}

.hero h1 {
  position: relative;
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(2.4rem, 6vw, 4rem);
  font-weight: 800;
  letter-spacing: -0.04em;
  line-height: 0.95;
}

.lede {
  position: relative;
  margin: 0.9rem 0 0;
  max-width: 38rem;
  color: var(--muted);
  font-size: 0.92rem;
}

.hero__cta {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  gap: 0.65rem;
  margin-top: 1.35rem;
}

.banner {
  margin: 0 0 1rem;
  padding: 0.8rem 1rem;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: rgba(184, 255, 60, 0.08);
}

.banner--error {
  border-color: rgba(255, 92, 92, 0.35);
  background: rgba(255, 92, 92, 0.1);
  color: #ffb0b0;
}

.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.75rem;
  margin-bottom: 1rem;
}

.grid {
  display: grid;
  grid-template-columns: 1.2fr 0.8fr;
  gap: 1rem;
  margin-bottom: 1rem;
}

.grid--wide {
  grid-template-columns: 1fr 1fr;
}

.log-panel {
  margin-bottom: 1rem;
}

.scan-form {
  display: grid;
  gap: 0.9rem;
}

.scan-form label,
.restore label {
  display: grid;
  gap: 0.4rem;
}

.scan-form label span,
.restore label span,
.hint {
  color: var(--muted);
  font-size: 0.75rem;
}

.scan-form input,
.restore input {
  width: 100%;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: rgba(0, 0, 0, 0.28);
  padding: 0.8rem 0.9rem;
  outline: none;
}

.scan-form input:focus,
.restore input:focus {
  border-color: var(--acid-dim);
  box-shadow: 0 0 0 3px rgba(184, 255, 60, 0.12);
}

.scan-form__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}

.hint {
  margin: 0;
  max-width: 22rem;
}

.current {
  margin-top: 1.2rem;
}

.current h3,
.restore h3 {
  margin: 0 0 0.65rem;
  font-family: var(--font-display);
  font-size: 0.95rem;
}

.kv {
  margin: 0;
  display: grid;
  gap: 0.9rem;
}

.kv dt {
  color: var(--muted);
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

.kv dd {
  margin: 0.25rem 0 0;
  word-break: break-all;
  font-family: var(--font-display);
  font-weight: 700;
}

.empty {
  color: var(--muted);
  font-size: 0.85rem;
}

.empty code {
  color: var(--acid);
}

.job-list {
  max-height: 28rem;
  overflow: auto;
  padding-right: 0.25rem;
}

.q-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.7rem;
}

.q-list li {
  display: flex;
  justify-content: space-between;
  gap: 0.8rem;
  align-items: center;
  padding: 0.85rem 0.9rem;
  border: 1px solid rgba(184, 255, 60, 0.12);
  border-radius: 14px;
  background: rgba(0, 0, 0, 0.22);
}

.q-list strong {
  display: block;
  font-family: var(--font-display);
}

.q-list span {
  color: var(--muted);
  font-size: 0.72rem;
}

.q-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
}

.restore {
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid rgba(184, 255, 60, 0.1);
  display: grid;
  gap: 0.8rem;
}

@media (max-width: 900px) {
  .stats,
  .grid,
  .grid--wide {
    grid-template-columns: 1fr;
  }

  .q-list li {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
