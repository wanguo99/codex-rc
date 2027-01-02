<script setup lang="ts">
import { backdropDismiss } from '../browser/backdropDismiss'
import { useDialogFocus } from '../accessibility/dialogFocus'

const props = defineProps<{ label: string; returnTo?: HTMLElement | null }>()
const emit = defineEmits<{ close: [] }>()
const { trap } = useDialogFocus('dialog', () => props.returnTo)

const backdropEvents = backdropDismiss(() => emit('close'))
</script>

<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      tabindex="-1"
      aria-modal="true"
      :aria-label="label"
      @keydown="trap"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <slot />
    </section>
  </div>
</template>
