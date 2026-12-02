<script setup lang="ts">
import { ref } from 'vue'
import type { ThreadSummary } from './types'
import { request } from './api'
const props = defineProps<{
  thread: ThreadSummary
  action: 'rename' | 'archive' | 'unarchive' | 'delete'
  archived: boolean
}>()
const emit = defineEmits<{ close: []; done: [] }>()
const labels = { rename: '重命名会话', archive: '归档会话', unarchive: '恢复归档', delete: '永久删除会话' }
const name = ref(props.thread.title),
  confirm = ref(''),
  busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const path = `/api/v1/threads/${encodeURIComponent(props.thread.id)}`
    const body = {
      archived: props.archived,
      ...(props.action === 'rename'
        ? { name: name.value.trim() }
        : props.action === 'delete'
          ? { confirmId: props.thread.id }
          : {}),
    }
    await request(
      props.action === 'rename' || props.action === 'delete' ? path : path + '/' + props.action,
      body,
      props.action === 'rename' ? 'PATCH' : props.action === 'delete' ? 'DELETE' : 'POST',
    )
    emit('done')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section class="dialog" role="dialog" aria-modal="true" :aria-label="labels[action]">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">SESSION LIFECYCLE</p>
          <h2>{{ labels[action] }}</h2>
        </div>
        <button class="icon-btn dialog-close" :disabled="busy" title="关闭" @click="emit('close')">×</button>
      </header>
      <form class="dialog-body lifecycle-form" @submit.prevent="submit">
        <p>
          <strong>{{ thread.title }}</strong>
        </p>
        <code class="mono">{{ thread.id }}</code><label v-if="action === 'rename'"
          >新名称<input v-model="name" maxlength="120" required /></label
        ><template v-else-if="action === 'delete'"
          ><p class="error">
            此操作将永久删除 Codex
            会话及其派生会话历史，不可撤销，不会回滚已经修改的文件。正在执行、等待审批或状态未知的会话不能删除。
          </p>
          <label
            >请手动输入 <strong>删除</strong> 确认<input
              v-model="confirm"
              autocomplete="off"
              placeholder="删除" /></label
        ></template>
        <p v-else-if="action === 'archive'">
          归档将从活动或历史列表移除会话，也可能归档派生会话。可在归档列表恢复，不会自动中断任务。
        </p>
        <p v-else>取消归档仅恢复历史记录，不会自动开始任务。</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div class="lifecycle-actions">
          <button type="button" class="outline" :disabled="busy" @click="emit('close')">取消</button
          ><button
            :class="action === 'delete' ? 'danger-button' : 'primary'"
            :disabled="
              busy || (action === 'rename' && !name.trim()) || (action === 'delete' && confirm !== '删除')
            "
          >
            {{ busy ? '处理中…' : labels[action] }}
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
  border: 1px solid #c6d1e0;
  border-radius: 8px;
}
.lifecycle-actions {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}
.danger-button {
  border: 0;
  border-radius: 8px;
  background: #b82435;
  color: white;
  padding: 10px 15px;
  font-weight: 600;
}
.danger-button:disabled {
  opacity: 0.45;
}
</style>
