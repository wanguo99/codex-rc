<script setup lang="ts">
import { APPROVAL_EAGER_TEXT_CHARS } from '../../../domain/interactionWindows'

defineProps<{
  text: string
  label: string
}>()
</script>

<template>
  <pre
    class="request-code"
    :class="{ 'request-code-long': text.length > APPROVAL_EAGER_TEXT_CHARS }"
    :aria-label="label + '完整内容'"
    :tabindex="text.length > APPROVAL_EAGER_TEXT_CHARS ? 0 : undefined"
    >{{ text }}</pre>
</template>
