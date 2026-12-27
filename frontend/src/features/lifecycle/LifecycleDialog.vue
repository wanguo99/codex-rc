<script setup lang="ts">
import { backdropDismiss } from '../../shared/browser/backdropDismiss'
import { defineAsyncComponent, onMounted, ref } from 'vue'
import type { DeleteDiagnostics, MenuLifecycleAction } from '../../domain/lifecycle'
import type { ThreadSummary } from '../../domain/session'
import { useDialogFocus } from '../../shared/accessibility/dialogFocus'
const props = defineProps<{
  thread: ThreadSummary
  action: MenuLifecycleAction
  archived: boolean
  environment: string
  blocked?: boolean
  reviewRequired?: boolean
  inspect: (signal: AbortSignal) => Promise<DeleteDiagnostics>
  perform: (name: string, savedSideChatIds?: string[]) => Promise<boolean>
}>()
const DeleteCheck = defineAsyncComponent(() => import('../../DeleteCheck.vue'))
const inspecting = ref(false)
const emit = defineEmits<{ close: []; done: []; records: [] }>()
const { trap } = useDialogFocus()
const labels = { rename: '重命名会话', unarchive: '恢复归档', delete: '永久删除会话' }
const name = ref(props.thread.title),
  busy = ref(false),
  error = ref('')
const cancelButton = ref<HTMLButtonElement | null>(null)
onMounted(() => {
  if (props.action === 'delete') cancelButton.value?.focus({ preventScroll: true })
})
async function submit(savedSideChatIds?: string[]) {
  if (busy.value || props.blocked || props.reviewRequired) return
  busy.value = true
  error.value = ''
  try {
    if (!(await props.perform(name.value, savedSideChatIds))) return
    emit('done')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

const backdropEvents = backdropDismiss(() => props.action !== 'rename' && !busy.value && emit('close'))
</script>
<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      :aria-label="labels[action]"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div>
          <h2>{{ labels[action] }}</h2>
        </div>
        <button class="icon-btn dialog-close" :disabled="busy" title="关闭" @click="emit('close')">×</button>
      </header>
      <form class="dialog-body lifecycle-form" @submit.prevent="action !== 'delete' && submit()">
        <p>
          <strong>{{ thread.title }}</strong>
          <span class="muted"> · {{ environment }}</span>
        </p>
        <code class="mono">{{ thread.id }}</code><label v-if="action === 'rename'"
          >新名称<input v-model="name" maxlength="120" required
        /></label>
        <p v-else-if="action === 'delete'" class="error">
          此操作将永久删除 Codex
          会话及其派生会话历史，不可撤销，不会回滚已经修改的文件。正在执行、等待审批或状态未知的会话不能删除。
        </p>
        <p v-else>取消归档仅恢复历史记录，不会自动开始任务。</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="reviewRequired" class="lifecycle-review">
          <p class="muted small">
            上次操作尚未确认结果。请查看记录，在原终端核对后标记已核对，再重新确认本次操作。
          </p>
          <button type="button" class="outline" :disabled="busy" @click="emit('records')">
            核对上次操作
          </button>
        </div>
        <DeleteCheck
          v-if="action === 'delete' && inspecting && !reviewRequired"
          :inspect="inspect"
          :busy="busy"
          :blocked="blocked"
          :thread-id="thread.id"
          @checking="error = ''"
          @confirm="submit"
        />
        <div class="lifecycle-actions">
          <button
            v-if="action === 'delete' && !inspecting && !reviewRequired"
            type="button"
            class="outline"
            :disabled="busy || blocked"
            @click="inspecting = true"
          >
            检查占用
          </button>
          <button ref="cancelButton" type="button" class="outline" :disabled="busy" @click="emit('close')">
            取消</button
          ><button
            v-if="!inspecting"
            :type="action === 'delete' ? 'button' : 'submit'"
            :class="action === 'delete' ? 'danger-button' : 'primary'"
            :disabled="busy || blocked || reviewRequired || (action === 'rename' && !name.trim())"
            @click="action === 'delete' && submit()"
          >
            {{ busy ? '处理中…' : action === 'delete' ? '确认删除' : labels[action] }}
          </button>
        </div>
      </form>
    </section>
  </div>
</template>
<style scoped>
.lifecycle-form {
  display: grid;
  gap: 14px;
  overflow-wrap: anywhere;
}
.lifecycle-form label {
  display: grid;
  gap: 8px;
}
.lifecycle-form input {
  padding: 12px;
  border: 1px solid var(--field-border);
  border-radius: 8px;
}
.lifecycle-review {
  display: grid;
  gap: 8px;
}
.lifecycle-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  justify-content: flex-end;
}
.lifecycle-form :deep(.danger-button) {
  border: 0;
  border-radius: 8px;
  background: var(--danger-solid);
  color: var(--on-danger);
  padding: 10px 15px;
  font-weight: 600;
}
.lifecycle-form :deep(.danger-button:disabled) {
  opacity: 0.45;
}
</style>
