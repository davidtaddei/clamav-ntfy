<script setup lang="ts">
import type { JobInfo } from "~/types/api"

defineProps<{ job: JobInfo }>()

function formatTime(value: string | null) {
  if (!value) return "—"
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "short",
      timeStyle: "medium",
    }).format(new Date(value))
  } catch {
    return value
  }
}

function statusLabel(job: JobInfo) {
  if (job.kind === "freshclam") {
    if (job.scan_status === "running") return "updating"
    return job.ok ? "updated" : "failed"
  }
  return job.scan_status || "unknown"
}
</script>

<template>
  <article class="job" :data-status="job.scan_status || (job.ok ? 'ok' : 'error')">
    <div class="job__top">
      <span class="job__kind">{{ job.kind }}</span>
      <span class="job__status">{{ statusLabel(job) }}</span>
    </div>
    <p class="job__path">{{ job.path || "virus database" }}</p>
    <p class="job__meta">
      <span>{{ job.source }}</span>
      <span>{{ formatTime(job.finished_at || job.started_at || job.queued_at) }}</span>
    </p>
    <p v-if="job.message" class="job__msg">{{ job.message }}</p>
    <ul v-if="job.infected_files?.length" class="job__hits">
      <li v-for="hit in job.infected_files" :key="`${hit.path}:${hit.signature}`">
        <code>{{ hit.path }}</code>
        <span>{{ hit.signature }}</span>
      </li>
    </ul>
  </article>
</template>

<style scoped>
.job {
  padding: 0.95rem 1rem;
  border: 1px solid rgba(184, 255, 60, 0.12);
  border-radius: 14px;
  background: rgba(0, 0, 0, 0.22);
}

.job + .job {
  margin-top: 0.7rem;
}

.job__top {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.45rem;
}

.job__kind {
  text-transform: uppercase;
  letter-spacing: 0.08em;
  font-size: 0.68rem;
  color: var(--muted);
}

.job__status {
  text-transform: uppercase;
  letter-spacing: 0.06em;
  font-size: 0.68rem;
  color: var(--acid);
}

.job[data-status="infected"] .job__status,
.job[data-status="error"] .job__status {
  color: var(--danger);
}

.job[data-status="running"] .job__status {
  color: var(--warn);
}

.job__path {
  margin: 0;
  font-family: var(--font-display);
  font-size: 1rem;
  font-weight: 700;
  word-break: break-all;
}

.job__meta {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  margin: 0.4rem 0 0;
  color: var(--muted);
  font-size: 0.75rem;
}

.job__msg {
  margin: 0.55rem 0 0;
  color: var(--text);
  font-size: 0.8rem;
}

.job__hits {
  list-style: none;
  margin: 0.7rem 0 0;
  padding: 0;
  display: grid;
  gap: 0.4rem;
}

.job__hits li {
  display: grid;
  gap: 0.15rem;
  padding: 0.55rem 0.65rem;
  border-radius: 10px;
  background: rgba(255, 92, 92, 0.08);
  border: 1px solid rgba(255, 92, 92, 0.22);
}

.job__hits code {
  font-family: var(--font-mono);
  font-size: 0.75rem;
  word-break: break-all;
}

.job__hits span {
  color: var(--danger);
  font-size: 0.72rem;
}
</style>
