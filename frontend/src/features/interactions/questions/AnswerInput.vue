<script setup lang="ts">
import { ref } from 'vue'
import type { Question } from '../../../domain/session'

const props = defineProps<{ question: Question; disabled: boolean }>()
const value = defineModel<string | undefined>({ required: true })
const emit = defineEmits<{ candidate: [value: string]; confirm: [] }>()
const composing = ref(false)

function keydown(event: KeyboardEvent) {
  if (
    event.key !== 'Enter' ||
    composing.value ||
    event.isComposing ||
    event.keyCode === 229 ||
    event.repeat ||
    props.disabled
  )
    return
  event.preventDefault()
  event.stopPropagation()
  emit('confirm')
}
</script>
<template>
  <input
    v-model="value"
    :type="question.isSecret ? 'password' : 'text'"
    :disabled="disabled"
    :aria-label="question.header + '：其他操作或答案'"
    placeholder="输入其他操作或答案"
    maxlength="8000"
    @input="emit('candidate', ($event.target as HTMLInputElement).value)"
    @compositionstart="composing = true"
    @compositionend="composing = false"
    @keydown="keydown"
    autocomplete="off"
  />
</template>
