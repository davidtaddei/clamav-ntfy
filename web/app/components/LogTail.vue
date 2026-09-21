<script setup lang="ts">
import type { LogEntry } from "~/types/api"

const props = defineProps<{
  entries: LogEntry[]
  scanning?: boolean
}>()

const scroller = ref<HTMLElement | null>(null)
const stickToBottom = ref(true)

function onScroll() {
  const el = scroller.value
  if (!el) return
  const remaining = el.scrollHeight - el.scrollTop - el.clientHeight
  stickToBottom.value = remaining < 48
}

watch(
  () => props.entries.length,
  async () => {
    await nextTick()
    const el = scroller.value
    if (el && stickToBottom.value) {
      el.scrollTop = el.scrollHeight
    }
  },
)

function lineClass(line: string) {
  if (/ FOUND\b/.test(line) || /\berror\b/i.test(line)) return "is-bad"
  if (/: OK\b/.test(line) || /\bok\b/i.test(line)) return "is-ok"
  if (/start id=|end id=|freshclam/.test(line)) return "is-meta"
  return ""
}

function formatTs(ts: string) {
  try {
    return new Intl.DateTimeFormat(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(new Date(ts))
  } catch {
    return ts.slice(11, 19) || ts
  }
}
</script>

<template>
  <div class="log">
    <div
      ref="scroller"
      class="log__scroll"
      :data-live="scanning ? '1' : '0'"
      @scroll="onScroll"
    >
      <p v-if="!entries.length" class="log__empty">
        Waiting for scan output. Queued jobs stream file results here (last 500 lines).
      </p>
      <div
        v-for="(entry, idx) in entries"
        :key="`${entry.ts}-${idx}`"
        class="log__row"
        :class="lineClass(entry.line)"
      >
        <time>{{ formatTs(entry.ts) }}</time>
        <code>{{ entry.line }}</code>
      </div>
    </div>
  </div>
</template>

<style scoped>
.log {
  border: 1px solid rgba(184, 255, 60, 0.14);
  border-radius: 14px;
  background: rgba(0, 0, 0, 0.42);
  overflow: hidden;
}

.log__scroll {
  max-height: 22rem;
  overflow: auto;
  padding: 0.75rem 0.85rem;
  font-size: 0.78rem;
  line-height: 1.45;
}

.log__scroll[data-live="1"] {
  box-shadow: inset 0 0 0 1px rgba(184, 255, 60, 0.12);
}

.log__empty {
  margin: 0;
  color: var(--muted);
}

.log__row {
  display: grid;
  grid-template-columns: 4.6rem 1fr;
  gap: 0.65rem;
  padding: 0.12rem 0;
}

.log__row time {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.log__row code {
  font-family: var(--font-mono);
  white-space: pre-wrap;
  word-break: break-all;
  color: var(--text);
}

.log__row.is-ok code {
  color: var(--ok);
}

.log__row.is-bad code {
  color: var(--danger);
}

.log__row.is-meta code {
  color: var(--acid-dim);
}
</style>
