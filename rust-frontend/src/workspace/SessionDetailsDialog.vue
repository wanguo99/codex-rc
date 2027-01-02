<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import type { ActivityPage, SessionDetails, ThreadSummary, Turn } from '../domain/session'
import WorkspaceModal from '../shared/ui/WorkspaceModal.vue'

defineProps<{
  thread: ThreadSummary
  returnTo?: HTMLElement | null
  environment: string
  connected: boolean
  readOnly: boolean
  turns?: Turn[]
  loadDetails(signal: AbortSignal): Promise<SessionDetails>
  activityPage(turnId: string, cursor: string | null, signal: AbortSignal): Promise<ActivityPage>
}>()
const emit = defineEmits<{ close: [] }>()
const ThreadDetails = shallowRef<typeof import('../ThreadDetails.vue').default>()
const failed = ref(false)
let closed = false
onBeforeUnmount(() => (closed = true))
onMounted(async () => {
  try {
    const details = await import('../ThreadDetails.vue')
    if (!closed) ThreadDetails.value = details.default
  } catch {
    if (!closed) failed.value = true
  }
})

function exportLoadedTranscript(thread: Pick<ThreadSummary, 'id' | 'title'>, turns: Turn[]) {
  if (!window.confirm('导出当前已加载的会话内容？文件可能含敏感信息，将保存在此浏览器的下载目录。')) return
  const payload = { threadId: thread.id, title: thread.title, scope: 'loaded-view', turns }
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'codex-rc-' + thread.id + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>
<template>
  <WorkspaceModal label="会话详情" :return-to="returnTo" @close="emit('close')">
    <header class="dialog-header">
      <h2>会话详情</h2>
      <button class="dialog-close icon-btn" aria-label="关闭会话详情" @click="emit('close')">×</button>
    </header>
    <div class="dialog-body">
      <strong>{{ thread.title }}</strong>
      <p class="muted small">{{ environment }} · {{ thread.cwd }}</p>
      <ThreadDetails
        v-if="ThreadDetails"
        :thread="thread"
        :connected="connected"
        :read-only="readOnly"
        :turns="turns"
        :load-details="loadDetails"
        :activity-page="activityPage"
      />
      <p v-else-if="failed" class="error" role="alert">会话详情加载失败，请刷新页面后重试。</p>
      <p v-else class="muted small" role="status">正在加载会话详情…</p>
      <button class="outline" :disabled="!turns" @click="turns && exportLoadedTranscript(thread, turns)">
        导出已加载消息
      </button>
    </div>
  </WorkspaceModal>
</template>
