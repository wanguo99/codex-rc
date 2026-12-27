<script setup lang="ts">
import { useTemplateRef } from 'vue'
import { useVirtualBlock, type VirtualBlockProps } from './features/conversation'
const props = defineProps<VirtualBlockProps>()
const { showContent, placeholderStyle } = useVirtualBlock(props, useTemplateRef<HTMLElement>('element'))
</script>

<template>
  <section
    ref="element"
    class="turn"
    :class="{ 'turn-placeholder': !showContent }"
    :style="placeholderStyle"
    :aria-hidden="showContent ? undefined : true"
  >
    <slot v-if="showContent" />
  </section>
</template>
