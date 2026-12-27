<script setup lang="ts">
import WorkspacePanel from '../../shared/ui/WorkspacePanel.vue'
import ConnectionTutorial from './ConnectionTutorial.vue'

defineProps<{ mobile: boolean }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <WorkspacePanel title="使用教程" close-label="关闭使用教程" :mobile="mobile" @close="emit('close')">
    <ConnectionTutorial />
  </WorkspacePanel>
</template>
