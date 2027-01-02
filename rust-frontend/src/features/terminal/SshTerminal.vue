<script setup lang="ts">
import TerminalPane from './TerminalPane.vue'
import { useTerminalPanes, type TerminalHost, type TerminalEvents } from './useTerminalPanes'

const props = defineProps<TerminalHost>()
const emit = defineEmits<TerminalEvents>()
const confirmSystemPaste = defineModel<boolean>('confirmSystemPaste', { required: true })
const { panes, panels, slots, free, bind, controls } = useTerminalPanes(props, emit)
defineExpose(controls)
</script>

<template>
  <TerminalPane
    v-for="pane in panes"
    :key="pane.id"
    :ref="
      (el) => {
        if (el) panels.set(pane.id, el as InstanceType<typeof TerminalPane>)
        else panels.delete(pane.id)
      }
    "
    v-bind="bind(pane)"
    v-model:confirm-system-paste="confirmSystemPaste"
  >
    <button
      v-for="n in slots"
      :key="n"
      type="button"
      :aria-label="'终端 ' + n"
      :aria-pressed="pane.slot === n"
      @click="controls.show(n)"
    >
      {{ n }}
    </button>
    <button v-if="free && panes.length < 4" type="button" aria-label="添加终端" @click="controls.show(free)">
      ＋
    </button>
  </TerminalPane>
</template>
