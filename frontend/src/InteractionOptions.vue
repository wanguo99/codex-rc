<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{
  options: { value: string; label: string; description?: string }[]
  label: string
  disabled: boolean
  answered?: string
}>()
const active = defineModel<string | undefined>('active', { required: true })
const emit = defineEmits<{ confirm: [value: string] }>()
const index = computed(() => props.options.findIndex((option) => option.value === active.value))
function confirm(value: string) {
  if (props.disabled || !props.options.some((option) => option.value === value)) return
  active.value = value
  emit('confirm', value)
}
function keyboard(event: KeyboardEvent) {
  if (props.disabled || !props.options.length || event.isComposing || event.keyCode === 229) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    event.stopPropagation()
    const direction = event.key === 'ArrowDown' ? 1 : -1
    const next =
      index.value < 0
        ? direction > 0
          ? 0
          : props.options.length - 1
        : (index.value + direction + props.options.length) % props.options.length
    active.value = props.options[next].value
    ;(event.currentTarget as HTMLElement)
      .querySelectorAll<HTMLElement>('button.option')
      [next]?.focus({ preventScroll: true })
  } else if (event.key === 'Enter') {
    event.preventDefault()
    event.stopPropagation()
    const value = active.value
    if (!event.repeat && value !== undefined && index.value >= 0) confirm(value)
  }
}
</script>
<template>
  <div class="option-list" :tabindex="disabled ? -1 : 0" role="group" :aria-label="label" @keydown="keyboard">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      class="option"
      :class="{ chosen: active === option.value }"
      :disabled="disabled"
      :aria-pressed="active === option.value"
      @focus="active = option.value"
      @click="confirm(option.value)"
    >
      <span class="option-indicator" aria-hidden="true">{{
        answered === option.value ? '✓' : active === option.value ? '›' : ''
      }}</span>
      <span
        >{{ option.label }}<small v-if="option.description">{{ option.description }}</small></span
      >
      <span v-if="active === option.value" class="keycap" aria-hidden="true">↵</span>
    </button>
    <small class="muted">↑ ↓ 选择 · Enter 确认</small>
  </div>
</template>
