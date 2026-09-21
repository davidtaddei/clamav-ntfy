<script setup lang="ts">
defineProps<{
  label: string
  value: string
  tone?: "default" | "ok" | "warn" | "danger" | "live"
}>()
</script>

<template>
  <div class="stat" :data-tone="tone || 'default'">
    <span class="stat__label">{{ label }}</span>
    <span class="stat__value">{{ value }}</span>
  </div>
</template>

<style scoped>
.stat {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  padding: 1rem 1.1rem;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: linear-gradient(160deg, rgba(184, 255, 60, 0.05), transparent 60%);
}

.stat__label {
  color: var(--muted);
  font-size: 0.72rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.stat__value {
  font-family: var(--font-display);
  font-size: 1.35rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.stat[data-tone="ok"] .stat__value {
  color: var(--ok);
}

.stat[data-tone="warn"] .stat__value {
  color: var(--warn);
}

.stat[data-tone="danger"] .stat__value {
  color: var(--danger);
}

.stat[data-tone="live"] {
  animation: pulse-ring 1.8s ease infinite;
}

.stat[data-tone="live"] .stat__value {
  color: var(--acid);
}
</style>
