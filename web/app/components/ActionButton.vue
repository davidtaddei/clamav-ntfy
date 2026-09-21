<script setup lang="ts">
withDefaults(
  defineProps<{
    variant?: "primary" | "ghost" | "danger"
    disabled?: boolean
    loading?: boolean
    type?: "button" | "submit"
  }>(),
  {
    variant: "primary",
    type: "button",
  },
)

defineEmits<{ click: [] }>()
</script>

<template>
  <button
    class="btn"
    :class="[`btn--${variant}`, { 'is-loading': loading }]"
    :disabled="disabled || loading"
    :type="type"
    @click="$emit('click')"
  >
    <span class="btn__label"><slot /></span>
  </button>
</template>

<style scoped>
.btn {
  appearance: none;
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 0.7rem 1.15rem;
  cursor: pointer;
  transition:
    transform 0.15s ease,
    background 0.15s ease,
    border-color 0.15s ease,
    opacity 0.15s ease;
}

.btn:hover:not(:disabled) {
  transform: translateY(-1px);
}

.btn:active:not(:disabled) {
  transform: translateY(0);
}

.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn--primary {
  background: var(--acid);
  color: var(--ink);
  font-weight: 600;
}

.btn--primary:hover:not(:disabled) {
  background: #c9ff63;
}

.btn--ghost {
  background: transparent;
  border-color: var(--line);
  color: var(--text);
}

.btn--ghost:hover:not(:disabled) {
  border-color: var(--acid-dim);
  background: rgba(184, 255, 60, 0.06);
}

.btn--danger {
  background: rgba(255, 92, 92, 0.12);
  border-color: rgba(255, 92, 92, 0.35);
  color: #ff8d8d;
}

.btn--danger:hover:not(:disabled) {
  background: rgba(255, 92, 92, 0.2);
}

.is-loading .btn__label {
  opacity: 0.55;
}
</style>
